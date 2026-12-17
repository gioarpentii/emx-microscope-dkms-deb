# SPDX-License-Identifier: GPL-2.0-only
import importlib.util
import pathlib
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
VIDEO = '''#ifdef CONFIG_MEDIA_CONTROLLER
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
