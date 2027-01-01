from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import unittest

from tests.support.fixtures import isolated_environment, write_executable
from tests.support.chezmoi_render import render_template


REPO_ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")
ZSH = shutil.which("zsh")


class ShellStartupHarness(unittest.TestCase):
    def setUp(self) -> None:
        context = isolated_environment(prefix="shell-startup-")
        self.fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def write_home(self, relative: str, content: str) -> Path:
        destination = self.fixture.home / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        return destination

    def run_bash(
        self,
        script: str,
        *,
        env_updates: dict[str, str] | None = None,
        interactive: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        env = self.fixture.env.copy()
        if env_updates:
            env.update(env_updates)
        arguments = [BASH, "--noprofile", "--norc"]
        arguments.extend(["-ic" if interactive else "-c", script])
        return subprocess.run(
            arguments,
            cwd=self.fixture.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )

    def run_zsh(
        self,
        script: str,
        *,
        env_updates: dict[str, str] | None = None,
        interactive: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        env = self.fixture.env.copy()
        if env_updates:
            env.update(env_updates)
        return subprocess.run(
            [ZSH, "-df" + ("i" if interactive else ""), "-c", script],
            cwd=self.fixture.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )

    def render_with_path(self, relative: str, platform: str) -> str:
        env = os.environ.copy()
        env["PATH"] = self.fixture.env["PATH"]
        return render_template(relative, platform, environment=env)

    def pageant_stub(self) -> Path:
        calls = self.fixture.root / "pageant-calls"
        write_executable(self.fixture.home / "bin/wsl2-pageant.py",
                         f"#!/bin/sh\nprintf '%s|%s\\n' \"$*\" \"$SSH_AUTH_SOCK\" >> {shlex.quote(str(calls))}\n")
        return calls


@unittest.skipUnless(BASH, "bash is required")
class BashStartupTests(ShellStartupHarness):
    def test_pageant_startup_and_sset_use_shared_helper(self) -> None:
        calls = self.pageant_stub()
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "wsl2"))
        socket_path = str(self.fixture.root / "selected.sock")
        result = self.run_bash(f'source "{bashrc}"; sset; eval sunset; printf "sock=%s\\n" "${{SSH_AUTH_SOCK-unset}}"',
                               interactive=True, env_updates={"WSL2_PAGEANT_SSH_AUTH_SOCK": socket_path, "TERM": "dumb"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls.read_text().splitlines(), [f"--ensure|{socket_path}", f"--reset|{socket_path}"])
        self.assertIn("sock=unset", result.stdout)
    def test_noninteractive_startup_loads_only_beads_helper(self) -> None:
        self.write_home(
            ".local/share/beads-helpers.bash",
            "bd() { printf 'fixture-bd:%s\\n' \"$*\"; }\n",
        )
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "linux"))
        result = self.run_bash(f'source "{bashrc}"; bd show dots-1; printf "after\\n"')

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "fixture-bd:show dots-1\nafter\n")
        self.assertEqual(result.stderr, "")

    def test_noninteractive_startup_is_silent_without_optional_files(self) -> None:
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "linux"))
        result = self.run_bash(f'source "{bashrc}"')

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_wsl_interactive_environment_and_missing_pageant_tools_are_safe(self) -> None:
        for key in ("PLANNOTATOR_REMOTE", "SSH_TTY", "SSH_CONNECTION"):
            self.fixture.env.pop(key, None)
        calls = self.fixture.root / "calls.log"
        write_executable(
            self.fixture.fake_bin / "direnv",
            f"#!/bin/sh\nprintf 'direnv:%s\\n' \"$*\" >> {shlex.quote(str(calls))}\n",
        )
        write_executable(self.fixture.fake_bin / "nano", "#!/bin/sh\nexit 0\n")
        write_executable(self.fixture.fake_bin / "visudo", "#!/bin/sh\nexit 0\n")
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "wsl2"))
        result = self.run_bash(
            f'source "{bashrc}"; printf "%s\\n" "$LANG|$EDITOR|$SSH_AUTH_SOCK|${{PLANNOTATOR_REMOTE-unset}}"',
            interactive=True,
            env_updates={"TERM": "dumb"},
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        values = result.stdout.strip().split("|")
        self.assertEqual(values[0], "en_GB.UTF-8")
        self.assertNotEqual(values[1], "")
        self.assertEqual(values[2], "/tmp/wsl2-ssh-agent/ssh-agent.sock")
        self.assertEqual(values[3], "unset")
        self.assertEqual(calls.read_text(encoding="utf-8"), "direnv:hook bash\n")

    def test_mise_shims_are_prepended_once(self) -> None:
        shims = self.fixture.home / ".local/share/mise/shims"
        shims.mkdir(parents=True)
        write_executable(self.fixture.fake_bin / "direnv", "#!/bin/sh\nexit 0\n")
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "macos"))
        initial = f"{self.fixture.fake_bin}:/usr/bin:{shims}:/bin"
        result = self.run_bash(
            f'source "{bashrc}"; source "{bashrc}"; printf "%s\\n" "$PATH"',
            interactive=True,
            env_updates={"PATH": initial, "TERM": "dumb"},
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        entries = result.stdout.strip().split(os.pathsep)
        self.assertEqual(entries.count(str(shims)), 1)

    def test_rendered_macos_interactive_startup_without_direnv_is_silent(self) -> None:
        if shutil.which("direnv", path="/usr/bin:/bin"):
            self.skipTest("direnv is present on the pinned PATH")
        self.write_home(".config/dotfiles/versions/plannotator", "0.27.22\n")
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "macos"))
        result = self.run_bash(
            f'source "{bashrc}"',
            interactive=True,
            env_updates={"PATH": "/usr/bin:/bin", "TERM": "dumb"},
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        stderr = re.sub(
            r"\Abash: cannot set terminal process group \(-?\d+\): [^\n]+\n"
            r"bash: no job control in this shell\n", "", result.stderr,
        )
        self.assertEqual(stderr, "")

    def test_interactive_shell_discards_stale_pin_if_file_is_missing(self) -> None:
        bashrc = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "macos"))
        result = self.run_bash(
            f'source "{bashrc}"; printf "pin=%s\n" "${{PLANNOTATOR_PIN_VERSION-unset}}"',
            interactive=True,
            env_updates={"PLANNOTATOR_PIN_VERSION": "0.0.0", "TERM": "dumb"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pin=unset\n", result.stdout)
        self.assertIn("missing or unreadable Plannotator pin", result.stderr)


@unittest.skipUnless(BASH and ZSH and shutil.which("chezmoi"), "Bash, Zsh, and chezmoi are required")
class PrivateChezmoiAliasTests(ShellStartupHarness):
    def run_private_alias(self, shell: str) -> None:
        home = self.fixture.root / "home with spaces"
        config = home / ".config/chezmoi-private/chezmoi.toml"
        config.parent.mkdir(parents=True)
        source = self.fixture.root / "private source with spaces"
        source.mkdir()
        config.write_text(f"sourceDir = {json.dumps(str(source))}\n", encoding="utf-8")
        calls = self.fixture.root / "chezmoi-args.log"
        write_executable(
            self.fixture.fake_bin / "chezmoi",
            '#!/bin/sh\nprintf "%s\\n" "---" "$@" >> "$CZP_ARGS_LOG"\n'
            'case "$*" in *--probe-args*) exit 0 ;; esac\n'
            'exec "$CZP_REAL_CHEZMOI" "$@"\n',
        )
        environment = {
            "HOME": str(home),
            "CZP_ARGS_LOG": str(calls),
            "CZP_REAL_CHEZMOI": shutil.which("chezmoi") or "",
            "TERM": "dumb",
        }
        if shell == "bash":
            fragment = self.write_home(".bashrc", render_template("dot_bashrc.tmpl", "macos"))
            result = self.run_bash(
                f'source {shlex.quote(str(fragment))}\nczp source-path\nczp --probe-args "two words"',
                env_updates=environment,
                interactive=True,
            )
        else:
            fragment = self.write_home(
                ".local/share/zsh/70-git-custom-aliases.zsh",
                render_template("dot_local/share/zsh/70-git-custom-aliases.zsh.tmpl", "macos"),
            )
            result = self.run_zsh(
                f'alias cz=chezmoi\nsource {shlex.quote(str(fragment))}\n'
                'eval \'czp source-path; czp --probe-args "two words"\'',
                env_updates=environment,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(source))
        self.assertEqual(
            calls.read_text(encoding="utf-8").splitlines(),
            ["---", "--config", str(config), "source-path",
             "---", "--config", str(config), "--probe-args", "two words"],
        )

    def test_bash_uses_private_config_source(self) -> None:
        self.run_private_alias("bash")

    def test_zsh_uses_private_config_source(self) -> None:
        self.run_private_alias("zsh")


@unittest.skipUnless(ZSH, "zsh is required")
class ZshStartupOrderTests(ShellStartupHarness):
    ORDERED_HELPERS = (
        ".local/share/zsh/01-history-and-aliases.zsh",
        ".local/share/zsh-modern-cli-hints.zsh",
        ".local/share/beads-helpers.zsh",
        ".local/share/zsh/20-fzf-and-macos.zsh",
        ".local/share/zsh/30-opencode-env.zsh",
        ".local/share/zsh/40-session-env.zsh",
        ".local/share/zsh/50-visuals-editor.zsh",
        ".local/share/zsh/55-terminal-title.zsh",
        ".local/share/zsh/60-wsl-native-commands.zsh",
        ".local/share/zsh/65-package-wrappers.zsh",
        ".local/share/zsh/70-git-custom-aliases.zsh",
        ".local/share/zsh/80-path.zsh",
        ".local/share/zsh/90-late-integrations.zsh",
    )

    def test_missing_optional_files_produce_no_output_or_hang(self) -> None:
        calls = self.fixture.root / "antidote.log"
        self.write_home(
            ".antidote/antidote.zsh",
            'antidote() { print -r -- "$*" >> $ANTIDOTE_LOG; }\n',
        )
        zshrc = self.write_home(".zshrc", render_template("dot_zshrc.tmpl", "linux"))
        result = self.run_zsh(
            f'source "{zshrc}"',
            env_updates={
                "ANTIDOTE_LOG": str(calls),
                "PATH": f"{self.fixture.fake_bin}:/usr/bin:/bin",
            },
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")
        self.assertFalse(calls.exists())

    def test_helpers_load_in_order_and_opencode_installs_last(self) -> None:
        log = self.fixture.root / "startup.log"
        for relative in self.ORDERED_HELPERS:
            token = Path(relative).name
            body = f"print -r -- {token} >> $STARTUP_LOG\n"
            if relative.endswith("90-late-integrations.zsh"):
                body += "_opencode_install_shell_hooks() { print -r -- opencode >> $STARTUP_LOG; }\n"
            self.write_home(relative, body)
        zshrc = self.write_home(".zshrc", render_template("dot_zshrc.tmpl", "linux"))
        result = self.run_zsh(
            f'source "{zshrc}"', env_updates={"STARTUP_LOG": str(log)}
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        expected = [Path(relative).name for relative in self.ORDERED_HELPERS]
        expected.append("opencode")
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(), expected)

    def test_wsl_antidote_fsck_scope_and_empty_cache_cleanup(self) -> None:
        antidote_log = self.fixture.root / "antidote.log"
        self.write_home(
            ".antidote/antidote.zsh",
            "antidote() { print -r -- \"${GIT_CONFIG_COUNT:-unset}|$*\" >> $ANTIDOTE_LOG; }\n",
        )
        self.write_home(".zsh_plugins.txt", "plugin/example\n")
        static_cache = self.write_home(".zsh_plugins.zsh", "")
        zshrc = self.write_home(".zshrc", render_template("dot_zshrc.tmpl", "wsl2"))
        result = self.run_zsh(
            f'source "{zshrc}"; print -r -- "outside:${{GIT_CONFIG_COUNT:-unset}}"',
            env_updates={"ANTIDOTE_LOG": str(antidote_log), "WSL_DISTRO_NAME": "Debian"},
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "outside:unset\n")
        self.assertEqual(
            antidote_log.read_text(encoding="utf-8").splitlines(),
            [f"3|load {self.fixture.home}/.zsh_plugins.txt {self.fixture.home}/.zsh_plugins.zsh"],
        )
        self.assertFalse(static_cache.exists())


class FixtureInteractiveStartupTests(ShellStartupHarness):
    def startup_env(self) -> dict[str, str]:
        return {
            "HOME": str(self.fixture.home),
            "ZDOTDIR": str(self.fixture.home),
            "XDG_CONFIG_HOME": str(self.fixture.home / ".config"),
            "XDG_CACHE_HOME": str(self.fixture.home / ".cache"),
            "TMPDIR": str(self.fixture.root / "tmp"),
            "PATH": str(self.fixture.fake_bin),
            "TERM": "dumb",
            "LC_ALL": "C",
            "STARTUP_LOG": str(self.fixture.root / "startup.log"),
            "WSL_DISTRO_NAME": "FixtureDistro",
        }

    def run_startup(
        self, shell: str, command: str, *, env_updates: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = self.startup_env()
        if env_updates:
            env.update(env_updates)
        if shell == BASH:
            arguments = [shell, "--noprofile", "-ic", command]
        else:
            arguments = [shell, "--no-globalrcs", "-i", "-c", command]
        return subprocess.run(
            arguments,
            cwd=self.fixture.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )

    def install_direnv(self) -> None:
        write_executable(
            self.fixture.fake_bin / "direnv",
            "#!/bin/sh\n"
            'printf "direnv:%s\\n" "$*" >> "$STARTUP_LOG"\n',
        )

    def check_plannotator_remote_overrides(self, shell: str) -> None:
        self.install_direnv()
        self.write_home(".config/dotfiles/versions/plannotator", "0.28.23\n")
        command = (
            'printf "remote:%s|%s|%s|%s\\n" "${PLANNOTATOR_REMOTE+x}" '
            '"${PLANNOTATOR_REMOTE-}" "$PLANNOTATOR_PORT" "$PLANNOTATOR_PORTS_CLAUDE"'
        )
        for platform in ("wsl2", "macos"):
            if shell == BASH:
                self.write_home(".bashrc", render_template("dot_bashrc.tmpl", platform))
            else:
                self.write_home(".zshrc", render_template("dot_zshrc.tmpl", platform))
                self.write_home(
                    ".local/share/zsh/30-opencode-env.zsh",
                    render_template("dot_local/share/zsh/30-opencode-env.zsh.tmpl", platform),
                )
            for source in ("inherited", "env-file"):
                for value in (None, "", "1", "0", "true", "false"):
                    with self.subTest(platform=platform, source=source, value=value):
                        env_updates = {}
                        env_file = ""
                        if value is not None:
                            if source == "inherited":
                                env_updates["PLANNOTATOR_REMOTE"] = value
                            else:
                                env_file = f"PLANNOTATOR_REMOTE={shlex.quote(value)}\n"
                        self.write_home(".config/opencode/opencode.env", env_file)
                        result = self.run_startup(shell, command, env_updates=env_updates)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        presence = "" if value is None else "x"
                        self.assertEqual(
                            result.stdout,
                            f"remote:{presence}|{value or ''}|8999|9014-9019\n",
                        )
            self.write_home(".config/opencode/opencode.env", "")
            with self.subTest(platform=platform, source="ssh-environment"):
                result = self.run_startup(
                    shell, command,
                    env_updates={
                        "SSH_TTY": "/dev/pts/fixture",
                        "SSH_CONNECTION": "192.0.2.1 12345 192.0.2.2 22",
                    },
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "remote:||8999|9014-9019\n")

    @unittest.skipUnless(BASH, "bash is required")
    def test_bash_preserves_plannotator_remote_overrides(self) -> None:
        self.check_plannotator_remote_overrides(BASH)

    @unittest.skipUnless(ZSH, "zsh is required")
    def test_zsh_preserves_plannotator_remote_overrides(self) -> None:
        self.check_plannotator_remote_overrides(ZSH)

    @unittest.skipUnless(BASH, "bash is required")
    def test_bash_discovers_rc_and_loads_synthetic_environment(self) -> None:
        self.install_direnv()
        self.write_home(
            ".local/share/beads-helpers.bash",
            'printf "beads\\n" >> "$STARTUP_LOG"\n',
        )
        self.write_home(".bash_aliases", 'printf "aliases\\n" >> "$STARTUP_LOG"\n')
        self.write_home(
            ".config/opencode/opencode.env",
            "SYNTHETIC_STARTUP_VALUE=bash-fixture\n",
        )
        self.write_home(
            ".bashrc", render_template("dot_bashrc.tmpl", "wsl2", environment=self.startup_env())
        )

        result = self.run_startup(
            BASH,
            'printf "startup:%s|%s|%s|%s\\n" '
            '"$SYNTHETIC_STARTUP_VALUE" "${PLANNOTATOR_REMOTE-unset}" '
            '"$LANG" "$SSH_AUTH_SOCK"',
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "startup:bash-fixture|unset|en_GB.UTF-8|/tmp/wsl2-ssh-agent/ssh-agent.sock\n",
            result.stdout,
        )
        self.assertEqual(
            (self.fixture.root / "startup.log").read_text(encoding="utf-8").splitlines(),
            ["beads", "aliases", "direnv:hook bash"],
        )

    @unittest.skipUnless(ZSH, "zsh is required")
    def test_zsh_discovers_rc_and_loads_helpers_in_order(self) -> None:
        self.install_direnv()
        self.write_home(".config/opencode/opencode.env", "SYNTHETIC_STARTUP_VALUE=zsh-fixture\n")
        for relative in (
            ".local/share/zsh/01-history-and-aliases.zsh",
            ".local/share/beads-helpers.zsh",
            ".local/share/zsh/20-fzf-and-macos.zsh",
            ".local/share/zsh/50-visuals-editor.zsh",
            ".local/share/zsh/90-late-integrations.zsh",
        ):
            token = Path(relative).name
            body = f'print -r -- {token} >> "$STARTUP_LOG"\n'
            if token == "90-late-integrations.zsh":
                body += '_opencode_install_shell_hooks() { print -r -- opencode >> "$STARTUP_LOG"; }\n'
            self.write_home(relative, body)
        self.write_home(
            ".local/share/zsh/30-opencode-env.zsh",
            render_template("dot_local/share/zsh/30-opencode-env.zsh.tmpl", "wsl2"),
        )
        self.write_home(
            ".local/share/zsh/40-session-env.zsh",
            render_template("dot_local/share/zsh/40-session-env.zsh.tmpl", "wsl2"),
        )
        self.write_home(".zshrc", render_template("dot_zshrc.tmpl", "wsl2", environment=self.startup_env()))

        result = self.run_startup(
            ZSH,
            'print -r -- "startup:$SYNTHETIC_STARTUP_VALUE|${PLANNOTATOR_REMOTE-unset}|$LANG|$HISTFILE"',
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            f"startup:zsh-fixture|unset|en_GB.UTF-8|{self.fixture.home}/.debianwsl2_zsh_history\n",
            result.stdout,
        )
        self.assertEqual(
            (self.fixture.root / "startup.log").read_text(encoding="utf-8").splitlines(),
            [
                "01-history-and-aliases.zsh",
                "beads-helpers.zsh",
                "direnv:export zsh",
                "20-fzf-and-macos.zsh",
                "50-visuals-editor.zsh",
                "90-late-integrations.zsh",
                "opencode",
            ],
        )

    @unittest.skipUnless(ZSH, "zsh is required")
    def test_zsh_discovers_rc_without_optional_tools_or_environment_file(self) -> None:
        self.write_home(".zshrc", render_template("dot_zshrc.tmpl", "wsl2", environment=self.startup_env()))

        result = self.run_startup(
            ZSH, 'print -r -- "startup:${SYNTHETIC_STARTUP_VALUE:-absent}|$PLANNOTATOR_REMOTE"'
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "startup:absent|\n")
        self.assertFalse((self.fixture.root / "startup.log").exists())


@unittest.skipUnless(ZSH, "zsh is required")
class ModernCliHintTests(ShellStartupHarness):
    def source_hints(
        self,
        command: str,
        *,
        env_updates: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        hints = REPO_ROOT / "dot_local/share/zsh-modern-cli-hints.zsh"
        return self.run_zsh(f'source "{hints}"; {command}', env_updates=env_updates)

    def test_aliases_and_rgf_use_available_tools(self) -> None:
        log = self.fixture.root / "fzf.log"
        write_executable(
            self.fixture.fake_bin / "rg",
            "#!/bin/sh\nprintf 'alpha\\nbeta\\n'\n",
        )
        write_executable(
            self.fixture.fake_bin / "fzf",
            f"#!/bin/sh\nprintf '%s\\n' \"$*\" > {shlex.quote(str(log))}\nhead -n 1\n",
        )
        result = self.source_hints("alias ri; rgf needle")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rg -i", result.stdout)
        self.assertTrue(result.stdout.endswith("alpha\n"), result.stdout)
        self.assertEqual(log.read_text(encoding="utf-8"), "--query needle\n")

    def test_rgf_falls_back_without_fzf_and_fails_without_rg(self) -> None:
        write_executable(self.fixture.fake_bin / "rg", "#!/bin/sh\nprintf 'file.txt\\n'\nexit 7\n")
        isolated_path = {"PATH": str(self.fixture.fake_bin)}
        fallback = self.source_hints("rgf", env_updates=isolated_path)
        self.assertEqual(fallback.returncode, 7)
        self.assertIn("falling back", fallback.stderr)
        self.assertEqual(fallback.stdout, "file.txt\n")

        (self.fixture.fake_bin / "rg").unlink()
        missing = self.source_hints("rgf", env_updates=isolated_path)
        self.assertEqual(missing.returncode, 127)
        self.assertIn("rg is not available", missing.stderr)

    def test_antipattern_hints_skip_disabled_and_benign_commands(self) -> None:
        write_executable(self.fixture.fake_bin / "rg", "#!/bin/sh\nexit 0\n")
        write_executable(self.fixture.fake_bin / "pgrep", "#!/bin/sh\nexit 0\n")
        result = self.source_hints(
            "_nag_antipatterns 'cat file | grep term'; "
            "_nag_antipatterns 'grep term file | wc -l'; "
            "_nag_antipatterns 'ps aux | grep daemon'; "
            "_nag_antipatterns 'printf cat | grep'; "
            "ZSH_ANTIPATTERN_NAGS=0 _nag_antipatterns 'cat file | grep term'"
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr.count("hint:"), 3, result.stderr)

    def test_preexec_hook_is_interactive_only(self) -> None:
        hints = REPO_ROOT / "dot_local/share/zsh-modern-cli-hints.zsh"
        registration = (
            'if (( ${preexec_functions[(Ie)_nag_antipatterns]} )); '
            "then print -r -- registered; else print -r -- absent; fi"
        )
        noninteractive = self.run_zsh(
            f'source "{hints}"; {registration}'
        )
        interactive = self.run_zsh(
            f'source "{hints}"; {registration}',
            interactive=True,
            env_updates={"TERM": "dumb"},
        )

        self.assertEqual(noninteractive.returncode, 0, noninteractive.stderr)
        self.assertEqual(noninteractive.stdout.strip(), "absent")
        self.assertEqual(interactive.returncode, 0, interactive.stderr)
        self.assertEqual(interactive.stdout.strip(), "registered")


@unittest.skipUnless(ZSH, "zsh is required")
class ZshFragmentContractTests(ShellStartupHarness):
    def test_pageant_sset_and_healthcheck_use_shared_helper(self) -> None:
        calls = self.pageant_stub()
        fragment = self.write_home("60-wsl-native-commands.zsh", render_template("dot_local/share/zsh/60-wsl-native-commands.zsh.tmpl", "wsl2"))
        socket_path = str(self.fixture.root / "selected.sock")
        result = self.run_zsh(f'source "{fragment}"; sset; _wsl2_pageant_agent_ok; eval sunset; print -r -- "sock=${{SSH_AUTH_SOCK-unset}}"',
                              env_updates={"WSL2_PAGEANT_SSH_AUTH_SOCK": socket_path})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls.read_text().splitlines(), [f"--reset|{socket_path}", f"--check|{socket_path}"])
        self.assertIn("sock=unset", result.stdout)

    def test_git_helper_exposes_function_and_rejects_bad_arguments(self) -> None:
        helper = REPO_ROOT / "dot_local/share/git-helpers.zsh"
        result = self.run_zsh(
            f'source "{helper}"; '
            'print -r -- "${+functions[git_pull_rebase_then_apply_stash]}"; '
            "git_pull_rebase_then_apply_stash --unknown"
        )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "1\n")
        self.assertIn("unknown option", result.stderr)

    def test_git_helper_debug_exports_trace_to_git(self) -> None:
        log = self.fixture.root / "git.log"
        write_executable(
            self.fixture.fake_bin / "git",
            f"""#!/bin/sh
printf '%s|%s|%s\\n' "${{GIT_TRACE:-}}" "${{GIT_TRACE_SETUP:-}}" "$*" >> {shlex.quote(str(log))}
case "$*" in
  'rev-parse --is-inside-work-tree') printf 'true\\n' ;;
  'rev-parse --show-toplevel') pwd ;;
  'rev-parse --path-format=absolute --git-common-dir') printf '%s/.git\\n' "$PWD" ;;
  'status --porcelain') : ;;
esac
exit 0
""",
        )
        helper = REPO_ROOT / "dot_local/share/git-helpers.zsh"
        result = self.run_zsh(f'source "{helper}"; git_pull_rebase_then_apply_stash --debug')

        self.assertEqual(result.returncode, 0, result.stderr)
        lines = log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines)
        self.assertTrue(all(line.startswith("1|1|") for line in lines), lines)
        self.assertTrue(any(line.endswith("pull --rebase") for line in lines), lines)

    def test_wsl_command_resolution_prefers_linux_home_and_deduplicates_path(self) -> None:
        home_bin = self.fixture.home / "bin"
        home_bin.mkdir()
        preferred = write_executable(home_bin / "npm", "#!/bin/sh\nexit 0\n")
        fragment = self.write_home(
            "60-wsl-native-commands.zsh",
            render_template("dot_local/share/zsh/60-wsl-native-commands.zsh.tmpl", "wsl2"),
        )
        result = self.run_zsh(
            f'source "{fragment}"; '
            '_wsl2_prepend_path_entry "$HOME/bin"; _wsl2_prepend_path_entry "$HOME/bin"; '
            'print -r -- "$(_wsl2_resolve_native_path_command npm)"; '
            'print -r -- "${(j:|:)path}"'
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], str(preferred))
        self.assertEqual(lines[1].split("|").count(str(home_bin)), 1)

    def test_package_wrapper_propagates_failure_without_manifest_update(self) -> None:
        write_executable(self.fixture.fake_bin / "npm", "#!/bin/sh\nexit 23\n")
        fragment = self.write_home(
            "65-package-wrappers.zsh",
            self.render_with_path("dot_local/share/zsh/65-package-wrappers.zsh.tmpl", "linux"),
        )
        dotfiles = self.fixture.root / "dotfiles"
        (dotfiles / "configs").mkdir(parents=True)
        script = (
            '_resolve_preferred_command_path() { command -v "$1" >/dev/null; }; '
            '_run_preferred_command() { command "$@"; }; '
            f'source "{fragment}"; DOTFILES_REPO="{dotfiles}"; npm install -g fixture'
        )
        result = self.run_zsh(script)

        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertFalse((dotfiles / "configs/npm_globals.txt").exists())

    def test_session_and_editor_fragments_select_expected_values(self) -> None:
        write_executable(self.fixture.fake_bin / "nano", "#!/bin/sh\nexit 0\n")
        write_executable(self.fixture.fake_bin / "code", "#!/bin/sh\nexit 0\n")
        session = self.write_home(
            "40-session-env.zsh",
            render_template("dot_local/share/zsh/40-session-env.zsh.tmpl", "wsl2"),
        )
        editor = self.write_home(
            "50-visuals-editor.zsh",
            self.render_with_path("dot_local/share/zsh/50-visuals-editor.zsh.tmpl", "wsl2"),
        )
        result = self.run_zsh(
            "promptinit() { :; }; autoload() { :; }; "
            f'source "{session}"; source "{editor}"; '
            'print -r -- "$HISTFILE|$EDITOR|$VISUAL|$LANG"'
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        values = result.stdout.strip().split("|")
        self.assertTrue(values[0].endswith(".debianwsl2_zsh_history"), values[0])
        self.assertEqual(values[1], f"{self.fixture.fake_bin}/code --wait")
        self.assertEqual(values[2], values[1])
        self.assertEqual(values[3], "en_GB.UTF-8")


@unittest.skipUnless(ZSH and shutil.which("chezmoi") and shutil.which("jq"), "Zsh, chezmoi, and jq are required")
class OneDriveWrapperTests(ShellStartupHarness):
    LAST_RUN = "26.213.1101"
    STALE_CAMPAIGN = "26163.0823.0004"
    CASK_BUILD = "26.228.1122.0003"

    def setUp(self) -> None:
        super().setUp()
        self.calls = self.fixture.root / "calls"
        self.calls.touch()
        log = f"printf '%s %s\\n' \"${{0##*/}}\" \"$*\" >> {shlex.quote(str(self.calls))}\n"
        self.brew = write_executable(
            self.fixture.fake_bin / "brew",
            "#!/bin/sh\n" + log
            + 'case "$1" in\n'
            '  list) exit "${FAKE_LIST_RC:-0}" ;;\n'
            '  info) [ -n "$FAKE_CASK_BUILD" ] || exit 1\n'
            '        printf \'{"casks":[{"version":"%s"}]}\\n\' "$FAKE_CASK_BUILD" ;;\n'
            '  *) exit "${FAKE_BREW_RC:-0}" ;;\n'
            "esac\n",
        )
        write_executable(
            self.fixture.fake_bin / "defaults",
            '#!/bin/sh\n[ -n "$FAKE_CAMPAIGN" ] || exit 1\nprintf \'%s\\n\' "$FAKE_CAMPAIGN"\n',
        )
        write_executable(self.fixture.fake_bin / "curl", "#!/bin/sh\n" + log + "printf 404\n")
        for name in ("sudo", "installer", "osascript", "open"):
            write_executable(self.fixture.fake_bin / name, "#!/bin/sh\n" + log + "exit 97\n")
        self.fragment = self.write_home(
            "65-package-wrappers.zsh",
            self.render_with_path("dot_local/share/zsh/65-package-wrappers.zsh.tmpl", "macos"),
        )
        self.write_home(f"Library/Caches/OneDrive/qmlcache_{self.LAST_RUN}", "")

    def run_wrapper(
        self,
        script: str,
        *,
        installed: str = "26228.1122.0003",
        **env: str,
    ) -> subprocess.CompletedProcess[str]:
        installed_body = f"print -r -- {installed}" if installed else "return 1"
        settings = {"FAKE_CAMPAIGN": self.STALE_CAMPAIGN, "FAKE_CASK_BUILD": self.CASK_BUILD}
        result = self.run_zsh(
            "_resolve_preferred_command_path() { return 1; }; "
            f"source {shlex.quote(str(self.fragment))}; "
            f"DOTFILES_REPO={shlex.quote(str(self.fixture.root / 'dotfiles'))}; "
            f"_onedrive_installed_build() {{ {installed_body}; }}; "
            'update_brewfiles() { return "${FAKE_BREWFILE_RC:-0}"; }; '
            + script,
            env_updates={**settings, "ORIGINAL_BREW": str(self.brew), **env},
        )
        for forbidden in ("sudo", "installer"):
            self.assertFalse(
                [call for call in self.call_log() if call.split()[0] == forbidden], self.call_log()
            )
        return result

    def call_log(self) -> list[str]:
        return self.calls.read_text(encoding="utf-8").splitlines()

    def assert_repair_requests(self, build: str, script: str = "onedrive_repair", **env: str) -> None:
        result = self.run_wrapper(script, **env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"/Mac/Installers/{build}/universal/OneDrive.pkg returned HTTP 404", result.stderr)

    def assert_repair_refuses(self, **env: str) -> None:
        result = self.run_wrapper("onedrive_repair", **env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("could not determine which build to reinstall", result.stderr)
        self.assertFalse([call for call in self.call_log() if call.startswith("curl ")])

    def test_repair_uses_cask_build_when_preference_is_stale(self) -> None:
        self.assert_repair_requests(self.CASK_BUILD)

    def test_repair_accepts_cask_build_equal_to_last_run(self) -> None:
        self.assert_repair_requests("26.213.1101.0009", FAKE_CASK_BUILD="26.213.1101.0009")

    def test_repair_prefers_matching_preference(self) -> None:
        self.assert_repair_requests("26.213.1101.0009", FAKE_CAMPAIGN="26213.1101.0009")

    def test_repair_refuses_older_cask_build(self) -> None:
        self.assert_repair_refuses(FAKE_CASK_BUILD="26.212.1029.0001")

    def test_repair_refuses_when_cask_lookup_fails(self) -> None:
        self.assert_repair_refuses(FAKE_CASK_BUILD="")

    def test_repair_explicit_build_takes_precedence(self) -> None:
        self.assert_repair_requests(
            "26.145.0728.0010", "onedrive_repair 26145.0728.0010", FAKE_CAMPAIGN="26213.1101.0009"
        )
        self.assertFalse([call for call in self.call_log() if call.startswith("brew ")])

    def test_guard_warns_about_rollback_without_blaming_a_cask(self) -> None:
        result = self.run_wrapper("_onedrive_downgrade_guard", installed="26.139.0720")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("26.139.0720 is installed, but 26.213.1101 last ran", result.stderr)
        self.assertIn("onedrive_repair", result.stderr)
        self.assertNotIn("office", result.stderr.lower())

    def test_guard_is_silent_for_current_build(self) -> None:
        result = self.run_wrapper("_onedrive_downgrade_guard")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_guard_warns_when_recorded_app_is_missing(self) -> None:
        result = self.run_wrapper("_onedrive_downgrade_guard", installed="")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("OneDrive.app is missing", result.stderr)
        self.assertIn("onedrive_repair", result.stderr)

    def test_guard_is_silent_when_app_and_cask_are_absent(self) -> None:
        result = self.run_wrapper("_onedrive_downgrade_guard", installed="", FAKE_LIST_RC="1")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertIn("brew list --cask --versions onedrive", self.call_log())

    def test_brew_cu_runs_guard_and_preserves_exit_code(self) -> None:
        for code in (0, 23):
            with self.subTest(code=code):
                result = self.run_wrapper(
                    "brew cu --include-mas -a", installed="", FAKE_BREW_RC=str(code)
                )
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn("OneDrive.app is missing", result.stderr)
                self.assertIn("brew cu --include-mas -a", self.call_log())

    def test_brew_install_returns_its_own_exit_code(self) -> None:
        cases = (
            ("brew failure", {"FAKE_BREW_RC": "23"}, 23),
            ("success with guard warning", {}, 0),
            ("manifest failure", {"FAKE_BREWFILE_RC": "9"}, 9),
        )
        for name, env, expected in cases:
            with self.subTest(name):
                result = self.run_wrapper("brew install --cask fixture", installed="", **env)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertIn("OneDrive.app is missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
