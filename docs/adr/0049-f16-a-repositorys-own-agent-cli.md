# ADR-0049: Fix F16, a repository's own agent CLI launched headless (pattern P6)

## Context

- **ADR-0040 P6:** a repository's own agent CLI launched in a non-interactive mode. It accounts for two dev-2 misses in one repository, Zhu1Li/li-code. ADR-0040 O5 predicted dev-2 +2 and dev3 +0 for F16, fixed "in its general form: any in-repository agent entry point".
- **The two misses**, read in the fetched corpus on 2026-12-31:

| Label | Launch | What the launch reader (ADR-0016, ADR-0045) does with it today |
|---|---|---|
| li-code L0005 (`harbor/harbor_licode/agent.py:95`) | `self.exec_as_agent(environment, command=f"java -jar {LICODE_JAR} --print {shlex.quote(instruction)}")` | Reads a call's **positional** arguments only (`agent_cli._call_launch`). This command string is a **keyword** argument, so it is not read for any program, `claude` included (checked on a scratch file, 2026-12-31) |
| li-code L0006 (`harbor/swebench_live/run_licode.py:141`) | `sh(["docker", "exec", …, "/opt/jre/bin/java", "-jar", LICODE_JAR_CONT, "--print", problem], timeout=timeout_s)` | Reads the positional argument list, but `java` is not an executable in `agent_clis.yaml` |

- **What makes them agent launches** lives in the same repository:
  - `pom.xml` builds one executable jar: `maven-jar-plugin` and `maven-shade-plugin` both set `<mainClass>com.licode.app.LiCode</mainClass>`.
  - That entry point, `src/main/java/com/licode/app/LiCode.java`, parses `case "--print" -> { printInstruction = args[++i]; }`, and then: "Headless batch mode: run one instruction to completion, print result, exit."
  - The module's source tree (`src/main/java`) imports `com.anthropic` (`com/licode/llm/AnthropicClient.java`) and `com.openai` (`com/licode/llm/OpenAIClient.java`): the `java-anthropic` and `java-openai` entries of `raw_sdks.yaml`. So li-code meets the operator's SDK condition (rule 3 below), checked 2026-12-31 by reading the import lines; no detector was run.
  - `--print` is also the flag Claude Code documents for its headless mode, already a mode in `agent_clis.yaml` (ADR-0016, ADR-0045).
- **The diagnosis matches ADR-0040** (checked 2026-12-31): no reader connects a launch to a program the repository builds.
- **Other dev-set code launching a repository's own jar** (searched 2026-12-31 with grep, no detector): hexinfo/dat's `dat-cli/bin/dat.sh` runs `-jar "$JAR_FILE" ${ARGS[*]@Q}`, passing the user's arguments through with no flag of its own (the nearest existing negative). pentester-mcp's Python tools run third-party jars (ysoserial and others), which that repository does not build.

## The rule, in words (written before its code)

A launch is an agent-CLI launch (K1) when all four hold:

1. **It starts the repository's own program.** It is `java -jar <jar>`, and the scanned repository's build manifests name exactly one executable entry point class. The entry point is read where the build tools document it:
   - Maven: `<mainClass>` in a `maven-jar-plugin` `<archive><manifest>`, or in a `maven-shade-plugin` `ManifestResourceTransformer`; or `<Main-Class>` in that transformer's `<manifestEntries>`. A `${property}` value is read from the same `pom.xml`'s `<properties>`.
     - The shade examples page shows only the `<manifestEntries>` form. The transformer's own `<mainClass>` element is read because its API has `setMainClass(String mainClass)` and Maven maps configuration elements of an object given by an `implementation` attribute to its fields or setters (sources below). li-code's entry point also stands in its `maven-jar-plugin` manifest, the form the Maven Archiver reference documents.
   - Gradle: `mainClass` in the `application { }` block (`build.gradle` or `build.gradle.kts`).
   - Several distinct entry point classes make every such launch ambiguous, and none is reported. The jar's path is not compared with the artifact name, because harness code installs the jar wherever it likes (`/opt/licode/licode.jar`).
2. **It passes a headless flag that the entry point itself reads.** The flag is one of the flag modes of `agent_clis.yaml` (`-p`, `--print`, `--prompt`, `--acp`, as the vendors document them; ADR-0016). The entry point's own source file (the class named in rule 1, under the module's `src/main/java` or `src/main/kotlin`) compares an argument with that exact string literal: a `case "--print"` label, or an `equals` call with the literal.
3. **The jar's own source tree uses a model SDK or an agent framework (operator, 2026-12-31).** Some source file of the module that holds the manifest (the manifest's directory, test paths excluded) imports a package listed for Java in `raw_sdks.yaml` or `frameworks.yaml`. A jar with a `--print` flag and no model SDK is an ordinary tool.
4. **An existing launch reader sees the launch:** a shell command (ADR-0016), or a call's positional string arguments, command string or argument array in Python or TypeScript (ADR-0016, ADR-0045 F12a). `java` and its path (`/opt/jre/bin/java`) are accepted as the executable only under rules 1 to 3. No new way of finding launches is added: keyword arguments stay unread.

The finding sits on the launch, with framework `custom`, as for other in-repository agent CLIs.

**Not covered, and reported as missed:**
- **a launch whose command is a keyword argument, for any agent CLI** (`command="claude -p …"` is not read today either; li-code L0005 is this case). Reading keyword arguments would change the launch reader for every agent CLI, not only P6, so it is left out of F16 and stated in the README's limitations (operator, 2026-12-31);
- entry points declared in `package.json` `bin` or `pyproject.toml` `[project.scripts]` (no dev-set case);
- a jar the repository does not build, a flag read only in a helper file rather than in the entry point's own source, and launches that pass the user's arguments through (`"$@"`, as dat's does).

## Why the rule is not fitted to the repository that motivated it

- It names no repository, jar or class. It reads the build tools' documented entry-point fields, the headless flags the vendors already document in policy, and the SDK and framework lists already in policy.
- The flag has to be read by the program being launched, and that program has to use a model SDK or agent framework. That ties "headless agent" to the program's own code, not to the word `--print`, which non-agent CLIs also use. This answers ADR-0040's stated precision risk ("non-agent CLIs with a `--print` flag").
- **Single-repo evidence (ADR-0040 O5):** both P6 misses are in li-code. F16's dev-2 gain is not transfer evidence.

## Predicted gain (upper bound, written before any code; not changed after scoring)

| | dev-2 | dev3 | dev |
|---|---|---|---|
| F16 | **+1** (li-code L0006; to at most 134/146 = 0.9178, from today's 133) | **+0** (stays at 11/19 = 0.5789) | **+2** (L0056, L0057); L0007 stays negative |

- **Lower than ADR-0040's +2.** L0005's command is a keyword argument, which rule 4 leaves unread, so it stays a miss. Recorded here before any code, as ADR-0048 corrected its bound.
- **The one-repository effect.** The gain is in Zhu1Li/li-code (tp 2 to at most 3, fn 3 to at least 2, of 5). The per-repository average (18 repositories) rises from 0.7259 to at most 0.7370.
- **Main risk to precision:** a repository with one executable jar that imports a model SDK and whose entry point reads `-p` for an unrelated purpose (a port or a profile). Rule 2 needs the exact literal in the entry point itself, and rule 3 needs the SDK in the same module.

## Fixtures (dev; label commit before any code)

- **Positive, `bench/dev/python`:** a Maven module `coder/` with one shade `mainClass` (`dev.example.coder.Main`), whose entry point reads `case "--print"` and whose `llm/ModelClient.java` imports `com.anthropic`; `harness/coder_task.py` launches it as a positional command string (L0056) and as an argument list (L0057).
- **Negative, `bench/dev/java`:** a Maven module `tools/formatter/` with one `maven-jar-plugin` `mainClass` (`dev.example.fmt.FormatMain`), whose entry point reads `case "--print"` and which imports no model SDK; `scripts/format_sources.py` launches it with `--print` (L0007). The Java set's other sources (langchain4j, no build manifest) sit outside that module. A break that drops rule 3 must make this fixture a false positive.
- The unit tests add: two entry points (ambiguous, none reported), a flag not read by the entry point, a `${property}` main class, a Gradle `application { mainClass }`, and a keyword-argument launch (not read).

*Readings made while writing the code (recorded 2026-12-31, before F16 was scored):*
- Manifests, entry point sources and module sources are read only outside vendored and test paths, with regular expressions; no build tool runs and nothing is evaluated. XML comments are removed first.
- The repository's own CLI is one more entry in the launch readers' CLI list: executable `java`, modes the flags its entry point reads, and `-jar` required in the launch. Its provider is that of the first listed SDK or framework (by policy id) the module imports.
- A `case` label with several literals (`case "-p", "--print" ->`) reads each of them. A flag literal anywhere else in the entry point (a usage message) does not count.

## Result (2026-12-31, scored on committed code `0d65f4d`, scoring runs 53 and 54)

| | Predicted (upper bound) | Actual |
|---|---|---|
| dev-2, pooled recall | +1 (to at most 134/146 = 0.9178) | +1 (133 to 134/146 = 0.9178): li-code L0006 |
| dev-2, per-repository average (18 repositories) | 0.7259 to at most 0.7370 | 0.7259 to 0.7370 (+0.0111) |
| dev3 | +0 | +0 (stays at 11/19 = 0.5789) |
| dev | +2 (L0056, L0057), L0007 stays negative | +2 (79 to 81 of 86); false positives stay at 1; L0007 not reported |

- **The whole dev-2 gain comes from one repository** (Zhu1Li/li-code, tp 2 to 3, fn 3 to 2, of 5). Not transfer evidence. li-code L0005 (a keyword-argument launch) stays a miss, as predicted.
- No stratum on any dev set lost F1, so the 0.02 rule is met.

## Options considered

- **(a) Rules 1, 2 and 4 alone.** The first draft. It would report a jar that reads `--print` but has nothing to do with a model, such as the formatter fixture.
- **(a) with rule 3, the SDK or framework condition. Chosen (operator, 2026-12-31).**
- (b) Require a K1 finding elsewhere in the repository. Rejected: li-code's own agent loop (L0001) is still a miss, so the condition would depend on an unrelated detector.
- (c) Drop F16 and record it as dropped. The operator's choice if li-code failed rule 3; it does not.

## Decision

Option (a) with rule 3 (operator, 2026-12-31), with the formatter negative fixture and its break. dat.sh stays the nearest existing negative.

## Consequences

- A small reader for Maven and Gradle entry points, a check on the entry point's source, an import check on the entry point's module, and `java -jar` accepted by the launch reader under those conditions. Fixtures and breaks as for F12 to F15.
- F16 is scored on committed code with its own delta line, reported as pooled recall and per-repository average, with the one-repository statement.
- Keyword-argument launches stay a known limit in the README.

## Sources

- ADR-0040 (P6, O5), ADR-0016, ADR-0045 (F12a), ADR-0048 (the bound-correction precedent).
- The fetched dev-2 corpus (li-code `pom.xml`, `LiCode.java`, `llm/AnthropicClient.java`, `llm/OpenAIClient.java`, the two launch sites; dat `dat-cli/bin/dat.sh`; pentester-mcp), read 2026-12-31.
- "Reference – Apache Maven Archiver", https://maven.apache.org/shared/maven-archiver/ (accessed 2026-12-31): `mainClass` is "The `Main-Class` manifest entry."
- "Resource Transformers – Apache Maven Shade Plugin", https://maven.apache.org/plugins/maven-shade-plugin/examples/resource-transformers.html (accessed 2026-12-31): "The `ManifestResourceTransformer` allows existing entries in the `MANIFEST` to be replaced and new entries added." Its example sets "the `Main-Class` entry" with `<Main-Class>${app.main.class}</Main-Class>` inside `<manifestEntries>`.
- ManifestResourceTransformer API, https://maven.apache.org/plugins/maven-shade-plugin/apidocs/org/apache/maven/plugins/shade/resource/ManifestResourceTransformer.html (accessed 2026-12-31): `public void setMainClass(String mainClass)`, with no description; the page does not say how it maps to XML.
- "Guide to Configuring Plug-ins – Maven", https://maven.apache.org/guides/mini/guide-configuring-plugins.html (accessed 2026-12-31): "the child elements of the `<configuration>` element are mapped to fields, or setters, inside your Mojo"; for complex objects, a different class is named "with an `implementation` attribute".
- "The Application Plugin", Gradle User Manual, https://docs.gradle.org/current/userguide/application_plugin.html (accessed 2026-12-31): "The only mandatory configuration for the plugin is the specification of the main class (i.e. entry point) of the application." Example: `application { mainClass = "org.gradle.sample.Main" }`.

## Relabel line R17 (2026-12-31, labels committed in `75dceec`, before any F16 code)

- dev: 79 of 86 positives found, false positives 1 (unchanged). L0056 and L0057 are misses today, and L0007 is not reported, as predicted.
- dev-2 and dev3 unchanged (133/146, 11/19); scoring runs 51 and 52. The null detector finds 0 of 86.

## Status

Accepted 2026-12-31 (operator): option (a) with rule 3, after the F16 label commit (`75dceec`) and R17. The edit reported as made on disk after the draft was checked on 2026-12-31: it was this session's own scripted edit (the shade `<mainClass>` note and two source lines), with no other change; the repository has no git hooks, no pre-commit configuration and no Claude Code hooks.
