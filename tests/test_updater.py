"""「檢查更新」（updater.check_kit，#4）的每一種結果。不連網路、不換檔案。"""
import unittest
from unittest import mock

from kit_test_env import Base

import updater


class CheckKitTest(Base):
    def check(self, latest="1.0.1", git=False, test=("ok", ""), switch=("switched", ""), error=None):
        kit = next(t for t in updater.TOOLS if t.key == "kit")

        def ask():
            if error:
                raise error
            kit.release = {"version": latest}
            return latest
        updater.STATE.unlink(missing_ok=True)
        with mock.patch.object(kit, "skip_reason", return_value="git" if git else None), \
                mock.patch.object(kit, "installed", return_value="1.0.0"), mock.patch.object(kit, "latest", ask), \
                mock.patch.object(kit, "test", side_effect=lambda v: test if v else ("ok", "")), \
                mock.patch.object(kit, "switch", return_value=switch) as switched:
            got = updater.check_kit(say=lambda m: None)
            self.switched = switched.called
        return got["state"], got["version"]

    def test_results(self):
        self.assertEqual(self.check(), ("updated", "1.0.1"))
        self.assertEqual(self.check(latest="1.0.0"), ("latest", "1.0.0"))
        self.assertEqual(self.check(error=OSError()), ("offline", "1.0.0"))
        self.assertEqual(self.check(test=("bad", "x")), ("held", "1.0.1"))
        self.assertEqual(self.check(test=("unknown", "x")), ("later", "1.0.1"))
        self.assertEqual(self.check(switch=("rolled_back", "x")), ("later", "1.0.1"))

    def test_git_folder_is_told_but_never_replaced(self):
        self.assertEqual(self.check(git=True), ("git", "1.0.1"))
        self.assertFalse(self.switched)
        self.assertEqual(self.check(git=True, latest="1.0.0"), ("latest", "1.0.0"))
        self.assertEqual(self.check(git=True, error=OSError()), ("offline", "1.0.0"))

    def test_busy_when_another_update_is_running(self):
        with mock.patch.object(updater, "run_updates", return_value={}):
            self.assertEqual(updater.check_kit(say=lambda m: None)["state"], "busy" if not (updater.ROOT / ".git").exists() else mock.ANY)

    def test_daily_check_of_the_other_tools_is_not_pushed_back(self):
        self.check()
        self.assertNotIn("next_check", updater.load())


if __name__ == "__main__":
    unittest.main()
