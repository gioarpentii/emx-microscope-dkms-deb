# SPDX-License-Identifier: GPL-2.0-only
import importlib.util
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fixes', ROOT / 'scripts/apply-fixes.py')
fixes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixes)

CAMERA = '''\t\t/* Read chip ID from register 0xff */
\t\tret = i2c_smbus_read_word_data(client, 0xff);
\t\tif (ret < 0) {
\t\t\tcontinue;
\t\t}
\t\t/* Validate chip ID to be sure we have a Micron device */
\t\tif (id != swab16(ret))
\t\t\tcontinue;
\t\t/* Check chip ID */
\t\tswitch (id) {
\t\tcase 0x8431:
\t\t\tdev->em28xx_sensor = EM28XX_MT9M001;
'''
ALT_SELECTION = '''\tif (alt > 0 && alt < dev->num_alt) {
\t\tem28xx_videodbg("alternate forced to %d\\n", dev->alt);
\t\tdev->alt = alt;
\t\tgoto set_alt;
\t}
\tif (dev->analog_xfer_bulk)
\t\tgoto set_alt;
'''
VIDEO = ALT_SELECTION + '''static int em28xx_s_ctrl(struct v4l2_ctrl *ctrl)
{
	int ret = -EINVAL;

	switch (ctrl->id) {
	case V4L2_CID_AUDIO_MUTE:
		break;
	}
}
	/* Setup Videobuf2 for VBI capture */
''' + fixes.CONTROL_SETUP + '''
#ifdef CONFIG_MEDIA_CONTROLLER
\tret = v4l2_mc_create_media_graph(dev->media_dev);
\tif (ret) {
\t\tem28xx_v4l2_media_release(dev);
\t\tgoto unregister_dev;
\t}
#endif
'''


class FixTests(unittest.TestCase):
    def test_sensor_fix(self):
        output = fixes.fix_camera(CAMERA)
        self.assertIn('client->addr == 0x5d', output)
        self.assertIn('id == 0x8421 || id == 0x8431', output)
        self.assertIn('case 0x8421:\n\t\tcase 0x8431:', output)
        self.assertIn('if (id != swab16(ret))', output)
        with self.assertRaises(ValueError):
            fixes.fix_camera(output)

    def test_video_fix_preserves_error_cleanup(self):
        output = fixes.fix_video(VIDEO)
        self.assertIn('dev->em28xx_sensor == EM28XX_MT9M001', output)
        self.assertIn('ret = 0;', output)
        self.assertIn('em28xx_v4l2_media_release(dev);', output)
        self.assertIn('goto unregister_dev;', output)
        self.assertEqual(output.count('v4l2_mc_create_media_graph'), 1)

    def test_alt_quirk_rejects_source_drift(self):
        with self.assertRaises(ValueError):
            fixes.fix_video(VIDEO.replace('if (dev->analog_xfer_bulk)', 'if (changed)'))
        with self.assertRaises(ValueError):
            fixes.fix_video_alt(fixes.fix_video_alt(ALT_SELECTION))

    def test_sensor_control_registration_and_vbi_guard(self):
        output = fixes.fix_video(VIDEO)
        self.assertIn('V4L2_CID_EXPOSURE, 1, 2772, 1, 2772', output)
        self.assertIn('V4L2_CID_GAIN, 8, 64, 2, 8', output)
        self.assertIn('em28xx_mt9m001_write(dev, 0x09, ctrl->val)', output)
        self.assertIn('em28xx_mt9m001_write(dev, 0x35,', output)
        self.assertIn('ret = v4l2_ctrl_handler_setup(hdl);', output)
        self.assertIn('if (!em28xx_vbi_supported(dev))\n\t\treturn 0;', output)
        with self.assertRaises(ValueError):
            fixes.fix_video(VIDEO.replace(fixes.CONTROL_SETUP, 'changed'))
        with self.assertRaises(ValueError):
            fixes.fix_video(VIDEO.replace('Setup Videobuf2 for VBI capture',
                                         'changed'))

    @unittest.skipUnless(shutil.which('cc'), 'C compiler not available')
    def test_sensor_gain_and_i2c_write(self):
        source = """
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define EM28XX_MT9M001 1
#define le16_to_cpu(x) (x)
#define em28xx_videodbg(...) ((void)0)
#define interface_to_usbdev(x) (x)
struct usb_device { struct { int idVendor, idProduct; } descriptor; };
struct em28xx {
    struct usb_device *intf;
    int em28xx_sensor, is_webcam, i2c_adap[2], def_i2c_bus;
};
struct i2c_msg { int addr, len; u8 *buf; };
static int transferred, result = 1;
static u8 written[3];
static int i2c_transfer(int *adapter, struct i2c_msg *msg, int count)
{
    assert(*adapter == 42 && count == 1);
    assert(msg->addr == 0x5d && msg->len == 3);
    for (int i = 0; i < 3; i++)
        written[i] = msg->buf[i];
    transferred++;
    return result;
}
""" + fixes.SENSOR_HELPERS + """
int main(void)
{
    struct usb_device usb = {{0xeb1a, 0x2750}};
    struct em28xx dev = {&usb, EM28XX_MT9M001, 1, {0, 42}, 1};
    assert(em28xx_mt9m001_gain_reg(8) == 0x08);
    assert(em28xx_mt9m001_gain_reg(16) == 0x10);
    assert(em28xx_mt9m001_gain_reg(32) == 0x20);
    assert(em28xx_mt9m001_gain_reg(34) == 0x51);
    assert(em28xx_mt9m001_gain_reg(46) == 0x57);
    assert(em28xx_mt9m001_gain_reg(64) == 0x60);
    assert(em28xx_mt9m001_write(&dev, 0x09, 2772) == 0);
    assert(written[0] == 0x09 && written[1] == 0x0a && written[2] == 0xd4);
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == 0);
    assert(written[0] == 0x35 && written[1] == 0 && written[2] == 8);
    result = -ENXIO;
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == -ENXIO);
    result = 0;
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == -EIO);
    assert(transferred == 4);
    usb.descriptor.idVendor = 0x1234;
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == -EINVAL);
    usb.descriptor.idVendor = 0xeb1a;
    usb.descriptor.idProduct = 0x1234;
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == -EINVAL);
    usb.descriptor.idProduct = 0x2750;
    dev.em28xx_sensor = 0;
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == -EINVAL);
    dev.em28xx_sensor = EM28XX_MT9M001;
    dev.is_webcam = 0;
    assert(em28xx_mt9m001_write(&dev, 0x35, 8) == -EINVAL);
    assert(transferred == 4);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / 'sensor.c'
            exe = pathlib.Path(tmp) / 'sensor'
            src.write_text(source)
            subprocess.run(['cc', '-std=c99', '-Wall', '-Wextra', '-Werror',
                            str(src), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    @unittest.skipUnless(shutil.which('cc'), 'C compiler not available')
    def test_alt_quirk_selection(self):
        # Compile and exercise the generated C decision with minimal stubs.
        # The sentinel 7 represents the unchanged upstream automatic path.
        source = """
#include <assert.h>
#define EM28XX_MT9M001 1
#define le16_to_cpu(x) (x)
#define em28xx_videodbg(...) ((void)0)
struct fmt { int depth; };
struct v4l2 { struct fmt *format; };
struct usb_device { struct { int idVendor, idProduct; } descriptor; };
struct em28xx {
    int alt, num_alt, analog_xfer_bulk, em28xx_sensor;
    int alt_max_pkt_size_isoc[8];
};
static int select_alt(struct em28xx *dev, struct usb_device *udev,
                      struct v4l2 *v4l2, int alt)
{
    dev->alt = 0;
""" + fixes.fix_video_alt(ALT_SELECTION) + """
    dev->alt = 7;
set_alt:
    return dev->alt;
}
int main(void)
{
    struct fmt format = {8};
    struct v4l2 v4l2 = {&format};
    struct usb_device usb = {{0xeb1a, 0x2750}};
    struct em28xx dev = { .num_alt = 8, .em28xx_sensor = EM28XX_MT9M001,
                          .alt_max_pkt_size_isoc = {[4] = 2304} };
    assert(select_alt(&dev, &usb, &v4l2, 0) == 4);
    assert(select_alt(&dev, &usb, &v4l2, 2) == 2);
    assert(select_alt(&dev, &usb, &v4l2, 3) == 3);
    assert(select_alt(&dev, &usb, &v4l2, 7) == 7);
    dev.analog_xfer_bulk = 1;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 0);
    dev.analog_xfer_bulk = 0;
    usb.descriptor.idVendor = 0x1234;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 7);
    usb.descriptor.idVendor = 0xeb1a;
    usb.descriptor.idProduct = 0x1234;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 7);
    usb.descriptor.idProduct = 0x2750;
    dev.em28xx_sensor = 0;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 7);
    dev.em28xx_sensor = EM28XX_MT9M001;
    format.depth = 16;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 7);
    format.depth = 8;
    dev.num_alt = 4;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 7);
    dev.num_alt = 8;
    dev.alt_max_pkt_size_isoc[4] = 2048;
    assert(select_alt(&dev, &usb, &v4l2, 0) == 7);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / 'alt.c'
            exe = pathlib.Path(tmp) / 'alt'
            src.write_text(source)
            subprocess.run(['cc', '-std=c99', '-Wall', '-Wextra', '-Werror',
                            str(src), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_drift_rejected(self):
        for original, fn in [(CAMERA, fixes.fix_camera), (VIDEO, fixes.fix_video)]:
            with self.assertRaises(ValueError):
                fn('unrecognized source')
            with self.assertRaises(ValueError):
                fn(original * 2)

    def test_dkms_module_list(self):
        conf = ROOT / 'debian/em28xx-microscope-dkms.dkms'
        with tempfile.TemporaryDirectory() as tmp:
            config = pathlib.Path(tmp) / 'include/config/auto.conf'
            config.parent.mkdir(parents=True)
            cmd = ['bash', '-c', 'kernelver=6.12.95; kernel_source_dir="$1"; source "$2"; printf "%s\\n" "${BUILT_MODULE_NAME[@]}"', 'bash', tmp, str(conf)]
            config.write_text('CONFIG_VIDEO_EM28XX_ALSA=m\nCONFIG_VIDEO_EM28XX_RC=m\n')
            self.assertEqual(subprocess.check_output(cmd, text=True).splitlines(), ['em28xx','em28xx-v4l','em28xx-alsa','em28xx-rc'])
            config.write_text('CONFIG_VIDEO_EM28XX_DVB=m\n')
            self.assertEqual(subprocess.check_output(cmd, text=True).splitlines(), ['em28xx','em28xx-v4l','em28xx-dvb'])
            config.unlink()
            self.assertEqual(subprocess.check_output(cmd, text=True).splitlines(), ['em28xx','em28xx-v4l'])

    def test_build_rejects_unsupported_series(self):
        result = subprocess.run([str(ROOT/'dkms/build-module.sh'), '7.0.0', '/nonexistent'], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Unsupported kernel', result.stderr)


if __name__ == '__main__':
    unittest.main()
