#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Apply the targeted EM2750/MT9M001 fixes, fail on source drift."""
from pathlib import Path
import re
import sys


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected exactly one occurrence of {old!r}")
    return text.replace(old, new, 1)


def fix_camera(text):
    # Preserve the upstream probe logic except for known MT9M001 IDs at 0x5d.
    if re.search(r"^\s*case 0x8421:", text, re.MULTILINE):
        raise ValueError("MT9M001 revision 0x8421 already present; review upstream changes")
    start = '\t\t/* Read chip ID from register 0xff */\n'
    end = '\t\t/* Check chip ID */'
    if text.count(start) != 1:
        raise ValueError('Micron mirrored-ID check changed')
    pos = text.index(start)
    last = text.index(end, pos)
    block = text[pos:last]
    for token in ('i2c_smbus_read_word_data(client, 0xff)', 'if (id != swab16(ret))', 'continue;'):
        if token not in block:
            raise ValueError(f'Micron probe changed: missing {token}')
    guarded = ('\t\t/* MT9M001 0x8421 does not mirror its ID at register 0xff. */\n'
               '\t\tif (!(client->addr == 0x5d &&\n'
               '\t\t      (id == 0x8421 || id == 0x8431))) {\n' +
               ''.join('\t' + line if line.strip() else line for line in block.splitlines(keepends=True)) +
               '\t\t}\n')
    text = text[:pos] + guarded + text[last:]
    return replace_once(text, '\t\tcase 0x8431:', '\t\tcase 0x8421:\n\t\tcase 0x8431:')


def fix_video_alt(text):
    # Match the complete manual/bulk decision before the automatic selection.
    # Both pinned stable series have the same ordering. A changed anchor must
    # be reviewed, not silently patched into the wrong transfer path.
    anchor = ('\tif (alt > 0 && alt < dev->num_alt) {\n'
              '\t\tem28xx_videodbg("alternate forced to %d\\n", dev->alt);\n'
              '\t\tdev->alt = alt;\n'
              '\t\tgoto set_alt;\n'
              '\t}\n'
              '\tif (dev->analog_xfer_bulk)\n'
              '\t\tgoto set_alt;\n')
    quirk = ('''
\t/*
\t * EM2750 MT9M001: ALT 7 loses isoc data on the tested Pi;
\t * ALT 2 loses frame payload without USB errors. ALT 4
\t * (2304 bytes/microframe) passed a 1000-frame raw tail check
\t * at 1280x1024 in Bayer mode. Keep manual overrides and
\t * other modes intact.
\t */
\tif (alt == 0 &&
\t    le16_to_cpu(udev->descriptor.idVendor) == 0xeb1a &&
\t    le16_to_cpu(udev->descriptor.idProduct) == 0x2750 &&
\t    dev->em28xx_sensor == EM28XX_MT9M001 &&
\t    v4l2->format->depth == 8 &&
\t    dev->num_alt > 4 && dev->alt_max_pkt_size_isoc[4] == 2304) {
\t\tdev->alt = 4;
\t\tem28xx_videodbg("MT9M001: ALT 4 Bayer isoc quirk\\n");
\t\tgoto set_alt;
\t}
''')
    if 'MT9M001: ALT 4 Bayer isoc quirk' in text:
        raise ValueError('MT9M001 ALT 4 quirk already present; review upstream changes')
    return replace_once(text, anchor, anchor + quirk)


SENSOR_HELPERS = r"""static bool em28xx_mt9m001_microscope(struct em28xx *dev)
{
	struct usb_device *udev = interface_to_usbdev(dev->intf);

	return dev->em28xx_sensor == EM28XX_MT9M001 &&
	       dev->is_webcam &&
	       le16_to_cpu(udev->descriptor.idVendor) == 0xeb1a &&
	       le16_to_cpu(udev->descriptor.idProduct) == 0x2750;
}

/* MT9M001 global gain: units of 1/8; double the base gain above 4x. */
static u16 em28xx_mt9m001_gain_reg(unsigned int gain)
{
	return gain <= 32 ? gain : 0x40 | (gain / 2);
}

/* Use the adapter directly; the shared probe client address can change. */
static int em28xx_mt9m001_write(struct em28xx *dev, u8 reg, u16 value)
{
	u8 buf[] = { reg, value >> 8, value & 0xff };
	struct i2c_msg msg = {
		.addr = 0x5d,
		.len = sizeof(buf),
		.buf = buf,
	};
	int ret;

	if (!em28xx_mt9m001_microscope(dev))
		return -EINVAL;

	ret = i2c_transfer(&dev->i2c_adap[dev->def_i2c_bus], &msg, 1);
	if (ret != 1)
		return ret < 0 ? ret : -EIO;

	em28xx_videodbg("MT9M001: sensor register 0x%02x = 0x%04x\n",
			reg, value);
	return 0;
}

"""

CONTROL_SETUP = """	/* Reset image controls */
	em28xx_colorlevels_set_default(dev);
	v4l2_ctrl_handler_setup(hdl);
	ret = hdl->error;
	if (ret)
		goto unregister_dev;"""


def fix_sensor_controls(text):
    callback = 'static int em28xx_s_ctrl(struct v4l2_ctrl *ctrl)\n'
    text = replace_once(text, callback, SENSOR_HELPERS + callback)
    text = replace_once(text,
                        '\tint ret = -EINVAL;\n\n\tswitch (ctrl->id) {\n\tcase V4L2_CID_AUDIO_MUTE:',
                        '''	int ret = -EINVAL;

	switch (ctrl->id) {
	case V4L2_CID_EXPOSURE:
		return em28xx_mt9m001_write(dev, 0x09, ctrl->val);
	case V4L2_CID_GAIN:
		return em28xx_mt9m001_write(dev, 0x35,
					   em28xx_mt9m001_gain_reg(ctrl->val));
	case V4L2_CID_AUDIO_MUTE:''')
    # Apply defaults after camera initialization but before device registration.
    # The legacy gain is overridden only for the target microscope.
    return replace_once(text, CONTROL_SETUP, r'''	/* MT9M001: raw sensor exposure/gain controls */
	if (em28xx_mt9m001_microscope(dev)) {
		/* Shutter width in sensor row periods, not milliseconds. */
		v4l2_ctrl_new_std(hdl, &em28xx_ctrl_ops,
				  V4L2_CID_EXPOSURE, 1, 2772, 1, 2772);
		/* 8 = 1x, 46 = legacy 5.75x; start at unity gain. */
		v4l2_ctrl_new_std(hdl, &em28xx_ctrl_ops,
				  V4L2_CID_GAIN, 8, 64, 2, 8);
	}

	/* Reset image controls */
	em28xx_colorlevels_set_default(dev);
	ret = hdl->error;
	if (ret)
		goto unregister_dev;
	ret = v4l2_ctrl_handler_setup(hdl);
	if (ret && em28xx_mt9m001_microscope(dev)) {
		dev_err(&dev->intf->dev,
			"MT9M001: control setup failed (%d)\n", ret);
		goto unregister_dev;
	}
	if (em28xx_mt9m001_microscope(dev))
		dev_info(&dev->intf->dev,
			 "MT9M001: raw sensor exposure/gain controls initialized\n");''')


def fix_vbi_queue(text):
    # The VBI device and its lock are created only when VBI is supported.
    return replace_once(text, '\t/* Setup Videobuf2 for VBI capture */',
                        '\t/* Skip unregistered VBI queue (e.g. webcams). */\n'
                        '\tif (!em28xx_vbi_supported(dev))\n'
                        '\t\treturn 0;\n\n'
                        '\t/* Setup Videobuf2 for VBI capture */')


def fix_video(text):
    # Keep upstream error and cleanup paths intact (they differ by series).
    call = '\tret = v4l2_mc_create_media_graph(dev->media_dev);'
    replacement = ('\t/* The legacy MT9M001 path has no decoder/sensor subdevice. */\n'
                   '\tif (dev->em28xx_sensor == EM28XX_MT9M001) {\n'
                   '\t\tdev_info(&dev->intf->dev,\n'
                   '\t\t\t "MT9M001: skipping decoder media graph creation\\n");\n'
                   '\t\tret = 0;\n'
                   '\t} else {\n\t' + call + '\n\t}')
    return fix_vbi_queue(fix_sensor_controls(fix_video_alt(
        replace_once(text, call, replacement))))


def main():
    if len(sys.argv) != 2:
        raise SystemExit('Usage: apply-fixes.py PATH/TO/em28xx')
    directory = Path(sys.argv[1])
    camera, video = (directory / f'em28xx-{x}.c' for x in ('camera', 'video'))
    # Compute both changes before writing either file.
    updates = [(camera, fix_camera(camera.read_text())), (video, fix_video(video.read_text()))]
    for file, result in updates:
        file.write_text(result)


if __name__ == '__main__':
    main()
