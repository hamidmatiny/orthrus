"""ADR-0049 F16: a repository's own agent CLI, launched headless with ``java -jar``."""

from __future__ import annotations

from pathlib import Path

from orthrus.discover.static.own_cli import flags_read, gradle_main_classes, maven_main_classes
from orthrus.discover.static.scan import scan
from tests.discover.helpers import policy


def shade_pom(main: str, props: str = "") -> str:
    return f"""<project>
  {props}
  <build><plugins><plugin>
    <artifactId>maven-shade-plugin</artifactId>
    <configuration><transformers>
      <transformer implementation="org.apache.maven.plugins.shade.resource.ManifestResourceTransformer">
        <mainClass>{main}</mainClass>
      </transformer>
    </transformers></configuration>
  </plugin></plugins></build>
</project>
"""


def jar_pom(main: str) -> str:
    return f"""<project><build><plugins><plugin>
  <artifactId>maven-jar-plugin</artifactId>
  <configuration><archive><manifest><mainClass>{main}</mainClass></manifest></archive></configuration>
</plugin></plugins></build></project>
"""


ENTRY = """package app;

public final class Main {
    public static void main(String[] args) {
        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--print" -> run(args[++i]);
                default -> { }
            }
        }
    }
}
"""
CLIENT = "package app.llm;\n\nimport com.anthropic.client.okhttp.AnthropicOkHttpClient;\n\nclass C {}\n"
PLAIN = "package app.util;\n\nimport java.nio.file.Path;\n\nclass U {}\n"
LAUNCH_LIST = (
    "import subprocess\n\nJAR = '/opt/app/app.jar'\n\n\n"
    "def run(task):\n"
    "    return subprocess.run(['java', '-jar', JAR, '--print', task], check=False)\n"
)
LAUNCH_FSTRING = (
    "import shlex\n\nJAR = '/opt/app/app.jar'\n\n\n"
    "def run(box, task):\n"
    "    return box.run(f'java -jar {JAR} --print {shlex.quote(task)}')\n"
)


def repo(root: Path, files: dict[str, str]) -> list[tuple[str, int, str | None, str]]:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return [
        (f.file, f.line_start, f.framework, f.provider)
        for f in scan(root, policy()).findings
        if f.kind == "framework_agent"
    ]


def agent_repo(**overrides: str) -> dict[str, str]:
    files = {
        "cli/pom.xml": shade_pom("app.Main"),
        "cli/src/main/java/app/Main.java": ENTRY,
        "cli/src/main/java/app/llm/C.java": CLIENT,
        "harness/run.py": LAUNCH_LIST,
    }
    files.update(overrides)
    return {k: v for k, v in files.items() if v}


# ---------------------------------------------------------------- the rule, end to end
def test_an_argument_list_launch_of_the_own_agent_cli_is_found(tmp_path: Path) -> None:
    assert repo(tmp_path, agent_repo()) == [("harness/run.py", 7, "custom", "anthropic")]


def test_a_command_string_launch_of_the_own_agent_cli_is_found(tmp_path: Path) -> None:
    found = repo(tmp_path, agent_repo(**{"harness/run.py": LAUNCH_FSTRING}))
    assert found == [("harness/run.py", 7, "custom", "anthropic")]


def test_a_shell_launch_of_the_own_agent_cli_is_found(tmp_path: Path) -> None:
    sh = '#!/bin/sh\njava -jar /opt/app/app.jar --print "$TASK"\n'
    found = repo(tmp_path, agent_repo(**{"harness/run.py": "", "bin/run.sh": sh}))
    assert found == [("bin/run.sh", 2, "custom", "anthropic")]


def test_a_jar_whose_module_imports_no_model_sdk_is_an_ordinary_tool(tmp_path: Path) -> None:
    found = repo(tmp_path, agent_repo(**{"cli/src/main/java/app/llm/C.java": PLAIN}))
    assert found == []


def test_an_sdk_outside_the_entry_points_module_does_not_count(tmp_path: Path) -> None:
    files = agent_repo(**{"cli/src/main/java/app/llm/C.java": PLAIN})
    files["other/src/main/java/x/C.java"] = CLIENT
    assert repo(tmp_path, files) == []


def test_an_agent_framework_import_counts_like_a_model_sdk(tmp_path: Path) -> None:
    lc4j = "package app.llm;\n\nimport dev.langchain4j.service.AiServices;\n\nclass C {}\n"
    found = repo(tmp_path, agent_repo(**{"cli/src/main/java/app/llm/C.java": lc4j}))
    assert [f[:3] for f in found] == [("harness/run.py", 7, "custom")]


def test_two_entry_points_are_ambiguous_and_nothing_is_reported(tmp_path: Path) -> None:
    files = agent_repo()
    files["tool/pom.xml"] = jar_pom("tool.Other")
    assert repo(tmp_path, files) == []


def test_a_flag_the_entry_point_does_not_read_is_not_headless(tmp_path: Path) -> None:
    entry = ENTRY.replace('case "--print"', 'case "--verbose"')
    found = repo(tmp_path, agent_repo(**{"cli/src/main/java/app/Main.java": entry}))
    assert found == []


def test_java_without_jar_is_not_the_own_program(tmp_path: Path) -> None:
    launch = LAUNCH_LIST.replace("'-jar', JAR", "'-cp', JAR, 'app.Main'")
    assert repo(tmp_path, agent_repo(**{"harness/run.py": launch})) == []


def test_a_launch_passed_as_a_keyword_argument_is_not_read(tmp_path: Path) -> None:
    launch = LAUNCH_FSTRING.replace("box.run(f'", "box.exec(command=f'")
    assert repo(tmp_path, agent_repo(**{"harness/run.py": launch})) == []


def test_a_repository_without_a_build_manifest_has_no_own_cli(tmp_path: Path) -> None:
    assert repo(tmp_path, agent_repo(**{"cli/pom.xml": ""})) == []


# ---------------------------------------------------------------- the readers
def test_maven_reads_jar_plugin_shade_mainclass_and_shade_manifest_entries() -> None:
    entries = """<project><build><plugins><plugin>
  <artifactId>maven-shade-plugin</artifactId>
  <transformer implementation="x.ManifestResourceTransformer">
    <manifestEntries><Main-Class>a.Entries</Main-Class></manifestEntries>
  </transformer>
</plugin></plugins></build></project>"""
    assert maven_main_classes(jar_pom("a.Jar")) == ["a.Jar"]
    assert maven_main_classes(shade_pom("a.Shade")) == ["a.Shade"]
    assert maven_main_classes(entries) == ["a.Entries"]


def test_maven_resolves_a_property_and_drops_an_unresolved_one() -> None:
    props = "<properties><app.main>a.FromProp</app.main></properties>"
    assert maven_main_classes(shade_pom("${app.main}", props)) == ["a.FromProp"]
    assert maven_main_classes(shade_pom("${missing}")) == []


def test_maven_ignores_other_plugins_and_comments() -> None:
    other = jar_pom("a.X").replace("maven-jar-plugin", "exec-maven-plugin")
    commented = "<project><!--" + jar_pom("a.Y") + "--></project>"
    assert maven_main_classes(other) == []
    assert maven_main_classes(commented) == []


def test_gradle_reads_the_application_main_class() -> None:
    assert gradle_main_classes('application {\n    mainClass = "a.Groovy"\n}\n') == ["a.Groovy"]
    assert gradle_main_classes('application {\n  mainClass.set("a.Kts")\n}\n') == ["a.Kts"]
    assert gradle_main_classes('tasks.jar { mainClass = "a.No" }\n') == []


def test_flags_are_read_from_case_labels_and_equals_calls() -> None:
    flags = ("-p", "--print", "--prompt")
    assert flags_read('case "-x", "--print" -> go();', flags) == ("--print",)
    assert flags_read('if ("-p".equals(arg)) {}', flags) == ("-p",)
    assert flags_read('if (arg.equals("--prompt")) {}', flags) == ("--prompt",)
    assert flags_read('System.out.println("--print");', flags) == ()
