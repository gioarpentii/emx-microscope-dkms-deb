# SPDX-License-Identifier: GPL-2.0-only
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
KERNEL = '6.12.122+deb13-amd64'


class VerifyModulesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.compiled = self.root / 'modules'
        self.compiled.mkdir()
        self.work = self.root / 'work'
        self.config = self.root / 'auto.conf'
        self.config.write_text('CONFIG_VIDEO_EM28XX_ALSA=m\nCONFIG_VIDEO_EM28XX_DVB=m\nCONFIG_VIDEO_EM28XX_RC=m\n')
        mock = self.root / 'modinfo'
        mock.write_text('#!/bin/sh\n[ "$1" = -F ] && [ "$2" = vermagic ] || exit 1\ncat "$3"\n')
        mock.chmod(0o755)
        self.env = dict(os.environ, PATH=f'{self.root}:{os.environ["PATH"]}')

    def populate(self, suffixes):
        names = ('em28xx', 'em28xx-v4l', 'em28xx-alsa', 'em28xx-dvb', 'em28xx-rc')
        for name, suffix in zip(names, suffixes):
            (self.compiled / f'{name}{suffix}').write_text(f'{KERNEL} SMP mod_unload modversions\n')

    def verify(self):
        return subprocess.run(['bash', str(ROOT/'scripts/verify-modules.sh'), str(self.compiled), KERNEL, str(self.work), str(self.config)], text=True, capture_output=True, env=self.env)

    def test_plain_modules(self):
        self.populate(['.ko'] * 5)
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(list(self.work.iterdir())), 5)
        self.assertIn('Verified 5 modules', result.stdout)

    def test_compressed_modules_and_underscore_name(self):
        self.populate(['.ko.xz', '.ko.zst', '.ko.gz', '.ko.xz', '.ko'])
        (self.compiled/'em28xx-v4l.ko.zst').rename(self.compiled/'em28xx_v4l.ko.zst')
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(list(self.work.iterdir())), 5)
        self.assertTrue((self.work/'em28xx_v4l.ko.zst').exists())

    def test_wrong_abi_fails_loudly(self):
        self.populate(['.ko'] * 5)
        (self.compiled/'em28xx-v4l.ko').write_text('6.18.35-v8+ SMP\n')
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Kernel ABI mismatch', result.stderr)
        self.assertIn('6.18.35-v8+', result.stderr)

    def test_missing_enabled_companion_fails(self):
        self.populate(['.ko'] * 5)
        (self.compiled/'em28xx-rc.ko').unlink()
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Expected exactly one module for em28xx-rc, found 0', result.stderr)

    def test_duplicate_module_fails(self):
        self.populate(['.ko'] * 5)
        (self.compiled/'em28xx.ko.xz').write_text(f'{KERNEL} SMP\n')
        result = self.verify()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Expected exactly one module for em28xx, found 2', result.stderr)

    def test_optional_modules_not_configured(self):
        self.config.write_text('CONFIG_VIDEO_EM28XX=m\nCONFIG_VIDEO_EM28XX_V4L2=m\n')
        self.populate(['.ko', '.ko.xz'])
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Verified 2 modules', result.stdout)


if __name__ == '__main__':
    unittest.main()
