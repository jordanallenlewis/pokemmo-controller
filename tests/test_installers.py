"""The one-line installers, run the way users run them, on a local copy of the repo.

  Windows:      Get-Content install.ps1 | iex   (same as irm ... | iex)
  macOS/Linux:  sh < install.sh                 (same as curl ... | sh), under every shell found

POKEMMO_CONTROLLER_SRC points them at an archive built from this checkout.
Set POKEMMO_CONTROLLER_NETWORK_TESTS=1 to also test the "no Python" path, which
downloads uv and a private Python from GitHub.
"""
import os, re, shutil, subprocess, sys, tarfile, unittest, zipfile
from pathlib import Path
from urllib.parse import quote

from helpers import ROOT, Sandbox
import common

NETWORK = os.environ.get("POKEMMO_CONTROLLER_NETWORK_TESTS") == "1"
FILES = ["install.ps1", "install.sh", "LICENSE"] + [
    p.relative_to(ROOT).as_posix() for d in ("tools", "steam") for p in (ROOT / d).glob("*") if p.is_file()
    and not p.name.endswith(".pyc")]


UV_REFUSED = "The private Python download failed its safety check"
SH_TARGETS = ["x86_64-apple-darwin", "aarch64-apple-darwin", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"]
PS_TARGETS = ["x86_64-pc-windows-msvc", "aarch64-pc-windows-msvc"]


class UvPin(unittest.TestCase):
    """The private Python's uv is one pinned version with a SHA-256 for every target the installers pick."""

    def setUp(self):
        self.sh = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.ps = (ROOT / "install.ps1").read_text(encoding="utf-8")

    def test_no_latest_anywhere(self):
        for text in (self.sh, self.ps):
            self.assertNotIn("releases/latest", text)

    def test_versions_and_hashes_agree(self):
        v_sh = re.search(r"^UV_VERSION=(\S+)$", self.sh, re.M).group(1)
        v_ps = re.search(r"\$uvVersion = '([^']+)'", self.ps).group(1)
        self.assertEqual(v_sh, v_ps)
        self.assertRegex(v_sh, r"^\d+\.\d+\.\d+$")
        h_sh = dict(re.findall(r"^\s*([a-z0-9_]+-[a-z-]+)\) UV_SHA256=([0-9a-f]{64}) ;;$", self.sh, re.M))
        h_ps = dict(re.findall(r"'([a-z0-9_]+-pc-windows-msvc)'\s*=\s*'([0-9a-f]{64})'", self.ps))
        self.assertEqual(sorted(h_sh), sorted(SH_TARGETS))
        self.assertEqual(sorted(h_ps), sorted(PS_TARGETS))
        self.assertEqual(len(set(list(h_sh.values()) + list(h_ps.values()))), 6)

    def test_every_picked_target_has_a_hash(self):
        # the targets install.sh can build from uname, and install.ps1 from the architecture
        self.assertIn("$ARCH-apple-darwin", self.sh)
        self.assertIn("$ARCH-unknown-linux-gnu", self.sh)
        self.assertIn("aarch64", self.sh)
        self.assertIn("x86_64", self.sh)
        self.assertIn("$arch-pc-windows-msvc", self.ps)

    def test_no_branch_skips_the_check(self):
        self.assertIn('!= "$UV_SHA256"', self.sh)
        self.assertIn("-ne $uvSha256[$uvTarget]", self.ps)
        self.assertEqual(self.sh.count(UV_REFUSED), 1)
        self.assertEqual(self.ps.count(UV_REFUSED), 1)


def build_archive(dest: Path, kind):
    top = "pokemmo-controller-main/"
    if kind == "zip":
        out = dest / "src.zip"
        with zipfile.ZipFile(out, "w") as z:
            for f in FILES:
                z.write(ROOT / f, top + f)
    else:
        out = dest / "src.tar.gz"
        with tarfile.open(out, "w:gz") as t:
            for f in FILES:
                t.add(str(ROOT / f), top + f)
    return out


class InstallerBase(unittest.TestCase):
    kind = None

    def setUp(self):
        self.sb = Sandbox(name="Installer Täst")
        self.addCleanup(self.sb.cleanup)
        self.tmp = self.sb.root / "temp"
        self.tmp.mkdir()
        self.src = build_archive(self.sb.root.parent, self.kind)

    def env(self, **extra):
        e = dict(POKEMMO_CONTROLLER_SRC=str(self.src), POKEMMO_CONTROLLER_POKEMMO_DIR=str(self.sb.pokemmo),
                 POKEMMO_CONTROLLER_STEAM_DIR=str(self.sb.steam),
                 TEMP=str(self.tmp), TMP=str(self.tmp), TMPDIR=str(self.tmp))
        e.update(extra)
        return self.sb.env(**e)

    def snapshot(self):
        """Every file except the temp folder and PowerShell's own startup cache."""
        return {k: v for k, v in self.sb.snapshot().items()
                if not k.startswith("temp/") and "/Microsoft/" not in k
                and not (v is None and k.startswith("home/"))}  # empty folders in the fake home

    def check_round_trip(self, run):
        before = self.snapshot()
        r = run(False)
        self.assertIn(f"Installed v{common.VERSION}", r.stdout + r.stderr)
        self.assertIn("KEY_RING_FOCUS", self.sb.props.read_text(encoding="utf-8"))
        installed = self.snapshot()
        r = run(False)
        self.assertIn("Already up to date", r.stdout)
        self.assertEqual(installed, self.snapshot())
        r = run(True)
        self.assertIn("Removed", r.stdout)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(list(self.tmp.iterdir()), [], "installer left files in the temp folder")


@unittest.skipUnless(sys.platform == "win32", "Windows PowerShell")
class PowerShell(InstallerBase):
    kind = "zip"

    def ps(self, exe, uninstall, policy="Restricted", **env):
        script = str(Path(ROOT / "install.ps1"))
        body = (f"[scriptblock]::Create((Get-Content -Raw -LiteralPath '{script}'))"
                if uninstall else None)
        cmd = (f"& ({body}) -Uninstall" if uninstall
               else f"Get-Content -Raw -LiteralPath '{script}' | iex")
        # afterwards: the user's session must be as it was
        cmd += "; Write-Output \"EAP=$ErrorActionPreference LOC=$([uri]::EscapeDataString((Get-Location).Path))\""
        r = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", policy, "-Command", cmd],
                           env=self.env(**env), capture_output=True, text=True, cwd=str(self.sb.root.resolve()),
                           encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"EAP=Continue LOC={quote(str(self.sb.root.resolve()), safe='')}", r.stdout)
        self.assertNotIn("Exception", r.stderr)
        return r

    def round_trip(self, exe, **env):
        if not shutil.which(exe):
            self.skipTest(f"{exe} not installed")
        self.check_round_trip(lambda u: self.ps(exe, u, **env))

    def test_windows_powershell_5(self):
        self.round_trip("powershell")

    def test_powershell_7(self):
        self.round_trip("pwsh")

    @unittest.skipUnless(NETWORK, "set POKEMMO_CONTROLLER_NETWORK_TESTS=1")
    def test_without_python_uses_private_copy(self):
        self.round_trip("powershell", POKEMMO_CONTROLLER_FORCE_UV="1")

    def test_tampered_uv_is_refused_and_nothing_changes(self):
        """A uv download whose hash is not the pinned one stops the install: one sentence, no leftovers."""
        bad = self.sb.root.parent / "uv-tampered.zip"
        bad.write_bytes(b"not the real uv")
        self.addCleanup(bad.unlink)
        before = self.snapshot()
        script = ROOT / "install.ps1"
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"Get-Content -Raw -LiteralPath '{script}' | iex"],
                           env=self.env(POKEMMO_CONTROLLER_FORCE_UV="1", POKEMMO_CONTROLLER_UV_SRC=str(bad)),
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(UV_REFUSED, r.stdout + r.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_failure_is_reported_and_cleaned_up(self):
        self.sb.props.unlink()
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"Get-Content -Raw -LiteralPath '{ROOT / 'install.ps1'}' | iex"],
                           env=self.env(), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("main.properties", r.stdout + r.stderr)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_dry_run_passes_through_and_changes_nothing(self):
        before = self.snapshot()
        script = ROOT / "install.ps1"
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"& ([scriptblock]::Create((Get-Content -Raw -LiteralPath '{script}'))) -DryRun"],
                           env=self.env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Dry run", r.stdout)
        self.assertIn("would change:", r.stdout)
        self.assertEqual(before, self.snapshot())

    def test_extra_flags_reach_setup(self):
        """`--resolution 1920x1080` after the command is handed to setup.py (a bad value is refused by it)."""
        script = ROOT / "install.ps1"
        base = f"& ([scriptblock]::Create((Get-Content -Raw -LiteralPath '{script}')))"
        before = self.snapshot()
        r = subprocess.run(["powershell", "-NoProfile", "-Command", base + " -DryRun --resolution 1920x1080"],
                           env=self.env(), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Dry run", r.stdout)
        r = subprocess.run(["powershell", "-NoProfile", "-Command", base + " --resolution huge"],
                           env=self.env(), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Write it like 1920x1080", r.stdout + r.stderr)
        self.assertEqual(before, self.snapshot())

    def test_no_network(self):
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"Get-Content -Raw -LiteralPath '{ROOT / 'install.ps1'}' | iex"],
                           env=self.env(POKEMMO_CONTROLLER_SRC="https://127.0.0.1:9/nothing.zip"),
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Check your internet connection", r.stdout + r.stderr)
        self.assertEqual(list(self.tmp.iterdir()), [])


@unittest.skipIf(sys.platform == "win32", "POSIX shells")
class PosixShell(InstallerBase):
    kind = "tar"

    def sh(self, shell, uninstall, **env):
        args = [shell, "-s", "--", "--uninstall"] if uninstall else [shell]
        if shell == "zsh":
            args[1:1] = ["--emulate", "sh"]
        if shell == "busybox":
            args[1:1] = ["sh"]
        r = subprocess.run(args, input=(ROOT / "install.sh").read_bytes(), env=self.env(**env),
                           capture_output=True)
        r.stdout, r.stderr = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def round_trip(self, shell, **env):
        if not shutil.which(shell):
            self.skipTest(f"{shell} not installed")
        self.check_round_trip(lambda u: self.sh(shell, u, **env))

    def test_sh(self):
        self.round_trip("sh")

    def test_dash(self):
        self.round_trip("dash")

    def test_bash(self):
        self.round_trip("bash")

    def test_bash_posix_mode(self):  # what macOS /bin/sh is
        if not shutil.which("bash"):
            self.skipTest("bash not installed")
        self.check_round_trip(lambda u: self.sh_posix(u))

    def sh_posix(self, uninstall):
        args = ["bash", "--posix", "-s"] + (["--", "--uninstall"] if uninstall else [])
        r = subprocess.run(args, input=(ROOT / "install.sh").read_bytes(), env=self.env(), capture_output=True)
        r.stdout, r.stderr = r.stdout.decode(), r.stderr.decode()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_zsh(self):
        self.round_trip("zsh")

    def test_busybox_ash(self):
        self.round_trip("busybox")

    @unittest.skipUnless(NETWORK, "set POKEMMO_CONTROLLER_NETWORK_TESTS=1")
    def test_without_python_uses_private_copy(self):
        self.round_trip("sh", POKEMMO_CONTROLLER_FORCE_UV="1")

    def run_with_bad_uv(self, path=None):
        bad = self.sb.root.parent / "uv-tampered.tar.gz"
        bad.write_bytes(b"not the real uv")
        self.addCleanup(bad.unlink)
        env = self.env(POKEMMO_CONTROLLER_FORCE_UV="1", POKEMMO_CONTROLLER_UV_SRC=str(bad))
        if path is not None:
            env["PATH"] = path
        before = self.snapshot()
        r = subprocess.run(["sh"], input=(ROOT / "install.sh").read_bytes(), env=env, capture_output=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(UV_REFUSED.encode(), r.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_tampered_uv_is_refused_and_nothing_changes(self):
        self.run_with_bad_uv()

    def test_missing_hash_tool_stops_the_install(self):
        """No sha256sum or shasum: the same refusal, never a skipped check."""
        bin_dir = self.sb.root.parent / "bin-without-hash-tools"
        bin_dir.mkdir()
        self.addCleanup(shutil.rmtree, bin_dir, True)
        for tool in ("sh", "mktemp", "rm", "cp", "tar", "uname", "find", "head", "cut", "mkdir", "curl", "xcode-select", "gzip"):
            found = shutil.which(tool)
            if found:
                (bin_dir / tool).symlink_to(found)
        self.run_with_bad_uv(path=str(bin_dir))

    def test_dry_run_passes_through_and_changes_nothing(self):
        before = self.snapshot()
        r = subprocess.run(["sh", "-s", "--", "--dry-run"], input=(ROOT / "install.sh").read_bytes(),
                           env=self.env(), capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(b"Dry run", r.stdout)
        self.assertIn(b"would change:", r.stdout)
        self.assertEqual(before, self.snapshot())

    def test_extra_flags_reach_setup(self):
        """`sh -s -- --resolution 1920x1080` is handed to setup.py (a bad value is refused by it)."""
        before = self.snapshot()
        r = subprocess.run(["sh", "-s", "--", "--dry-run", "--resolution", "1920x1080"],
                           input=(ROOT / "install.sh").read_bytes(), env=self.env(), capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(b"Dry run", r.stdout)
        r = subprocess.run(["sh", "-s", "--", "--resolution", "huge"],
                           input=(ROOT / "install.sh").read_bytes(), env=self.env(), capture_output=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(b"Write it like 1920x1080", r.stdout + r.stderr)
        self.assertEqual(before, self.snapshot())

    def test_no_network(self):
        r = subprocess.run(["sh"], input=(ROOT / "install.sh").read_bytes(), capture_output=True,
                           env=self.env(POKEMMO_CONTROLLER_SRC="https://127.0.0.1:9/nothing.tar.gz"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(b"Check your internet connection", r.stderr)
        self.assertEqual(list(self.tmp.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
