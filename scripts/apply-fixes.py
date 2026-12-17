#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Apply the previously hardware-tested EM2750/MT9M001 fixes, fail on drift."""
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


def fix_video(text):
    # Keep upstream error and cleanup paths intact (they differ by series).
    call = '\tret = v4l2_mc_create_media_graph(dev->media_dev);'
    replacement = ('\t/* The legacy MT9M001 path has no decoder/sensor subdevice. */\n'
                   '\tif (dev->em28xx_sensor == EM28XX_MT9M001) {\n'
                   '\t\tdev_info(&dev->intf->dev,\n'
                   '\t\t\t "MT9M001: skipping decoder media graph creation\\n");\n'
                   '\t\tret = 0;\n'
                   '\t} else {\n\t' + call + '\n\t}')
    return replace_once(text, call, replacement)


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
