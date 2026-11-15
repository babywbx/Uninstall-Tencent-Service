from test_uts import EXECUTE, ROOT_STAT, UtsFixture


LIB = "usr/lib/x86_64-linux-gnu"
RUN_REAL = r'''
run() {
  record "run $*"
  [[ "$1" != ldconfig ]] || return 0
  command "$@"
}
'''
PACKAGES = ROOT_STAT + EXECUTE + r'''
dpkg-query() { return 1; }
dpkg() { return 0; }
root_crontab() { :; }
'''


class OnionTests(UtsFixture):
    def setUp(self):
        super().setUp()
        self.enable_proc()
        self.lib = self.root / LIB
        self.lib.mkdir(parents=True)
        self.preload = self.root / "etc/ld.so.preload"
        self.library = self.lib / "libonion_security.so.1.0.19"
        self.link = self.lib / "libonion.so"

    def install_libraries(self):
        self.library.write_bytes(b"\x7fELF")
        self.link.symlink_to(self.library.name)

    def install_onion(self):
        self.install_libraries()
        self.preload.write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        for name in ("ld.so.preload_bak", "ld.so.preload_bak_onion"):
            (self.root / "etc" / name).write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        agent = self.root / "usr/local/sa/agent"
        agent.mkdir(parents=True)
        (agent / "secu-tcs-agent").write_text("agent\n")
        checker = self.root / "usr/local/qcloud/onion_check"
        checker.mkdir(parents=True)
        (checker / "install.sh").write_text("#!/bin/bash\n")
        for name in ("onion_check.tgz", "onion.log"):
            (self.root / "usr/local/qcloud" / name).write_text("data\n")
        backup = self.root / "usr/bin/bash_onion_sap1013.old"
        backup.parent.mkdir(parents=True)
        backup.write_bytes(b"\x7fELF")
        self.rc_local = self.root / "etc/rc.local"
        self.rc_local.write_text(
            "#!/bin/sh -e\n"
            "/usr/local/qcloud/rps/set_rps.sh >/tmp/setRps.log 2>&1\n"
            "# secu-tcs-agent bootstart, install at Mon Jan 27 15:39:31 CST 2026\n"
            f"{self.root}/usr/local/sa/agent/secu-tcs-agent-mon-safe.sh > /dev/null 2>&1\n"
            "exit 0\n"
        )
        self.rc_local.chmod(0o755)
        (self.root / "etc/rc.d").mkdir()
        (self.root / "etc/rc.d/rc.local").symlink_to("../rc.local")

    def test_preload_keeps_other_entries(self):
        self.preload.write_text(
            "/usr/lib/libjemalloc.so.2 /lib/x86_64-linux-gnu/libonion.so\n"
            "/opt/libkeep.so:/lib/libonion_security.so.1.0.19\n"
            "/opt/libonion.so.0\n"
        )
        self.preload.chmod(0o644)
        result = self.run_shell(RUN_REAL + 'clean_preload "$UTS_TEST_ROOT/etc/ld.so.preload"\n')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.preload.read_text(), "/usr/lib/libjemalloc.so.2\n/opt/libkeep.so\n/opt/libonion.so.0\n")
        self.assertEqual(self.preload.stat().st_mode & 0o777, 0o644)
        self.assertIn(f"Removing /lib/x86_64-linux-gnu/libonion.so from {self.preload}", result.stdout)
        self.assertIn(f"Removing /lib/libonion_security.so.1.0.19 from {self.preload}", result.stdout)

    def test_preload_without_onion_is_untouched(self):
        self.preload.write_text("/usr/lib/libjemalloc.so.2\n")
        result = self.run_shell(RUN_REAL + 'clean_preload "$UTS_TEST_ROOT/etc/ld.so.preload"\n')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.events.read_text(), "")
        self.assertEqual(self.preload.read_text(), "/usr/lib/libjemalloc.so.2\n")

    def test_preload_with_only_onion_is_removed(self):
        self.preload.write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        result = self.run_shell(RUN_REAL + 'clean_preload "$UTS_TEST_ROOT/etc/ld.so.preload"\n')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self.preload.exists())

    def test_dry_run_previews_preload_changes(self):
        self.preload.write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        result = self.run_shell(
            self.real_function("run")
            + 'exec 3>&1\nDRY_RUN=1\nclean_preload "$UTS_TEST_ROOT/etc/ld.so.preload"\n'
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"[DRY-RUN] remove /lib/x86_64-linux-gnu/libonion.so from {self.preload}", result.stdout)
        self.assertEqual(self.preload.read_text(), "/lib/x86_64-linux-gnu/libonion.so\n")

    def test_symlinked_preload_is_refused_and_libraries_are_kept(self):
        self.install_libraries()
        target = self.root / "etc/preload.real"
        target.write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        self.preload.symlink_to(target.name)
        result = self.run_shell(RUN_REAL + PACKAGES + "uninstall_onion\n")
        self.assert_failed(result)
        self.assertIn(f"Refusing non-regular preload file: {self.preload}.", result.stderr)
        self.assertTrue(self.library.exists())
        self.assertTrue(self.link.is_symlink())
        self.assertEqual(target.read_text(), "/lib/x86_64-linux-gnu/libonion.so\n")

    def test_uninstall_removes_all_onion_remnants(self):
        self.install_onion()
        result = self.run_shell(RUN_REAL + PACKAGES + "uninstall_onion\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        for relative in (
            "etc/ld.so.preload",
            "etc/ld.so.preload_bak",
            "etc/ld.so.preload_bak_onion",
            f"{LIB}/libonion.so",
            f"{LIB}/libonion_security.so.1.0.19",
            "usr/bin/bash_onion_sap1013.old",
            "usr/local/sa",
            "usr/local/qcloud/onion_check",
            "usr/local/qcloud/onion_check.tgz",
            "usr/local/qcloud/onion.log",
        ):
            with self.subTest(path=relative):
                self.assertFalse((self.root / relative).exists() or (self.root / relative).is_symlink())
        self.assertEqual(
            self.rc_local.read_text(),
            "#!/bin/sh -e\n/usr/local/qcloud/rps/set_rps.sh >/tmp/setRps.log 2>&1\nexit 0\n",
        )
        self.assertEqual(self.rc_local.stat().st_mode & 0o777, 0o755)
        self.assertTrue((self.root / "etc/rc.d/rc.local").is_symlink())
        self.assertIn("run ldconfig", self.events.read_text())
        verify = self.run_shell(
            PACKAGES + "agent_processes() { :; }\nverify_services() { return 0; }\nverify_uninstall\n"
        )
        self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)

    def test_package_owned_library_is_kept(self):
        self.install_libraries()
        self.preload.write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        result = self.run_shell(RUN_REAL + PACKAGES + "dpkg-query() { printf 'libonion-dev: %s\\n' \"$2\"; }\nuninstall_onion\n")
        self.assert_failed(result)
        self.assertIn(f"Keeping {self.link}: it belongs to a package", result.stderr)
        self.assertTrue(self.library.exists())
        self.assertTrue(self.link.is_symlink())
        self.assertFalse(self.preload.exists())
        self.assertNotIn("run ldconfig", self.events.read_text())

    def test_bash_backup_is_kept_when_bash_differs_from_its_package(self):
        backup = self.root / "usr/bin/bash_onion_sap1013.old"
        backup.parent.mkdir(parents=True)
        backup.write_bytes(b"\x7fELF")
        result = self.run_shell(
            RUN_REAL + PACKAGES + "dpkg() { printf '??5??????   /bin/bash\\n'; }\nuninstall_onion\n"
        )
        self.assert_failed(result)
        self.assertIn("the system bash does not match its package", result.stderr)
        self.assertTrue(backup.exists())

    def test_agent_cron_line_is_recognized(self):
        line = f"* * * * * {self.root}/usr/local/sa/agent/secu-tcs-agent-mon-safe.sh > /dev/null 2>&1"
        result = self.run_shell(f"cron_agent_line '{line}' 0 /sa/agent/\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_verification_reports_onion_remnants(self):
        self.install_onion()
        result = self.run_shell(
            PACKAGES + "agent_processes() { :; }\nverify_services() { return 0; }\nverify_uninstall\n"
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"The onion library is still listed in {self.preload}.", result.stderr)
        self.assertIn(f"Leftover onion library remains: {self.link}.", result.stderr)
        self.assertIn(f"Leftover onion library remains: {self.library}.", result.stderr)
        self.assertIn("Startup entry remains in", result.stderr)
        self.assertIn(f"Installation path remains: {self.root / 'usr/local/sa/agent'}.", result.stderr)
        self.assertIn(f"Leftover file remains: {self.root / 'usr/bin/bash_onion_sap1013.old'}.", result.stderr)

    def test_plan_lists_onion_and_asks_for_a_reboot(self):
        self.preload.write_text("/lib/x86_64-linux-gnu/libonion.so\n")
        result = self.run_shell("DRY_RUN=1\nshow_plan\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("  [remove] Internal security agent (onion)", result.stdout)
        self.assertIn("reboot after cleanup", result.stdout)
