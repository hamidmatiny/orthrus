# ADR-0048: Fix F15, tool values written as a call, a chain, a spread or a local's member (pattern P4, cause corrected)

## Context

- **ADR-0040 P4** described five dev-2 misses in elbruno/mafclaw as Microsoft Agent Framework extension methods (`AsHarnessAgent`, `AsAIAgent`) "on an unrecognised receiver". ADR-0040 O5 predicted dev-2 +5 and dev3 +0 for F15, fixed "in its general form: any receiver".
- **That cause was wrong** (diagnosis 2026-12-31, reported to the operator before any F15 code). Every one of the five calls already matches its signature, wrappers included (`new TracingChatClient(...).AsHarnessAgent(...)` is read as `<expr>.AsHarnessAgent`). Each call turns every built-in off (`Disable… = true`), so it is an agent only if it has tools, and the tools are written in a form the readers do not see:

| Label | Tools as written | Why it is missed |
|---|---|---|
| mafclaw L0022 (`44-research-write-review/WorkflowAgents.cs`) | `Tools = workflow.CreateTools().ToList()` | a call chain: the tree-sitter reader gives it no name, where the Python reader reads `tools=w.create_tools()` as tools |
| mafclaw L0029 (`47-approved-report/ReportAgents.cs`) | the same | the same |
| mafclaw L0040 (`51-mcp-tools-agent/Program.cs`) | `Tools = [.. tools.Cast<AITool>()]` | a spread of a call: unread by the tree-sitter reader, and by the Python reader (`[*t.cast()]`) |
| mafclaw L0031 (`session-04/code/Agent/FinanceAgentFactory.cs`) | `ChatOptions = harnessOptions.ChatOptions`, where `harnessOptions` is a local assigned `new HarnessAgentOptions { ChatOptions = new ChatOptions { Tools = tools } }` earlier in the same method | a member of a local options variable is not followed |
| mafclaw L0015 (`31-codeact-agent/Program.cs`) | no `Tools`; `FileAccessStore = new FileSystemAgentFileStore(workingDirectory)` | the option that adds file-access tools is not in the signature |

- **Microsoft's documentation on `FileAccessStore`** (Agent Framework source doc comments, the text of its API reference, pinned at `ad78075`, read 2026-12-31):
  - `HarnessAgentOptions.FileAccessStore`: "Gets or sets the `AgentFileStore` that enables the `FileAccessProvider`. … When null (the default), no `FileAccessProvider` is added and the agent has no file access tools. When set, a `FileAccessProvider` is included in the agent's context providers."
  - `FileAccessProvider`: "An `AIContextProvider` that provides file access tools to an agent for writing, reading, deleting, listing, searching, and editing files. … This provider exposes the following tools to the agent: `file_access_write`, `file_access_read`, …"
  - `HarnessAgentOptions.AIContextProviders` is documented only as "additional `AIContextProvider` instances to include in the agent pipeline", with nothing said about tools, so it is **not** read as tools. Miss 31 is included because of `FileAccessStore` alone.
- **Today's over-read, found while writing the negatives:** both readers name an empty collection constructor as a tool. C# `Tools = new List<AITool>()` reads as the tool `List`, and Python `tools=list()` as the tool `list`. `Tools = []` and `tools=[]` are already read as empty.

## The rule, in words (written before its code)

In every language, a framework signature's tools option (its `tool_keys` and `tool_paths`) counts as bound tools when its value is any of:
- **a call result or a call chain** (`w.create_tools()`, `workflow.CreateTools().ToList()`, `registry.load().enabled()`), named by the first call of the chain (`workflow.CreateTools`);
- **a spread** inside a list (`[.. tools.Cast<AITool>()]`, `[*toolkit.get_tools()]`, `[...tools]`), named by what is spread;
- **a member of a local options variable** (`harnessOptions.ChatOptions`), read as that member of the object literal or initializer the variable is assigned, **only when the assignment is in the same function as the agent call and comes before it**. A variable assigned in another function, a parameter or a field is not followed. This applies where the reader records object initializers and literals (the tree-sitter languages); Python options are keyword arguments and need no such step.

An **empty collection stays empty**: a collection literal with no elements (`[]`, `Tools = []`), and a collection constructor called with no arguments and no elements (C# `new List<AITool>()`, Python `list()`, `tuple()`, `set()`). These give no tools, as `[]` already does.

**Options that add tools by the vendor's documentation are policy data.** The Agent Framework harness signature (`cs-agent-framework-harness`) gains `FileAccessStore` as a tools option, with the tool name `file_access`, citing the doc comments above. A non-null value counts as tools.

**Not covered, and reported as missed:** tools set on the options object after it is built (`options.ChatOptions!.Tools = [tool]` on a later line is read today only where the value is already literal), options built in another function or passed in as a parameter, `AIContextProviders` (no documented tools), and tools that only a callee's return value reveals.

*Readings made while writing the code (recorded 2026-12-31, before F15 was scored):*
- **Collections are policy data.** The collection constructors are `collection_constructor` entries in `policy/surfaces/scope.yaml` (Python `list`, `tuple`, `set`, `frozenset`, `dict`; C# `List`, `HashSet`, `Collection`, `LinkedList`; Java `ArrayList`, `LinkedList`, `HashSet`, `ArrayDeque`; TypeScript `Array`, `Set`, `Map`). A call to any other name with no arguments (`get_tools()`, `new ToolSet()`) still counts as tools, so a tools object built by a constructor is not lost.
- **Names.** A chain is named by its first call (`workflow.CreateTools`, reported as the tool `CreateTools`); a spread by what it spreads (`[.. mcpTools.Cast<AITool>()]` gives `Cast`, the first call of the spread chain). Tool names keep the last dotted segment, as before.
- **Where the empty rule applies.** It applies to a tools option's own value, in every place a signature reads tools: keyword tools (`tool_keys`), a positional tools argument, member paths (`tool_paths`), tools options and fluent `.tools(...)` chain arguments. A constructor inside a list (`[new WeatherTool()]`) is a tool, not an empty collection.
- **`FileAccessStore = null`** reads as no value and adds no tools.
- **The Python keyword path already counted** any non-empty value as tools (R16's finding), so for Python F15 changes only names and the empty-constructor case.

## Why the rule is not fitted to the repository that motivated it

- It names no repository, file or project type. The call/chain/spread reading makes the tree-sitter reader do what the Python reader already does for `tools=w.create_tools()`, and applies it to every signature in every language.
- The same-function limit is ordinary local data flow; it does not follow values across functions, files or parameters.
- `FileAccessStore` is read because Microsoft documents it as adding tools, in policy with that source; `AIContextProviders` is left out because Microsoft does not.
- **Single-repo evidence (ADR-0040 O5):** all five misses are in one repository, elbruno/mafclaw. F15's dev-2 gain is marked unproven until draw #2; it is **not transfer evidence**.
- It stays within ADR-0040's F15 slot and P4's five misses, so the closed list stays closed (operator, 2026-12-31).

## Predicted gain (upper bound, written before any code; not changed after scoring)

| Label | Predicted |
|---|---|
| mafclaw L0022, L0029 | found: a call chain |
| mafclaw L0040 | found: a spread |
| mafclaw L0031 | found: a member of a local in the same method |
| mafclaw L0015 | found: `FileAccessStore` |

| | dev-2 | dev3 |
|---|---|---|
| F15 | **+5** (to at most 133/146 = 0.9110, from today's 128) | **+0** (stays at 11/19 = 0.5789) |

- The operator's bound was +4, or +5 with miss 31. Microsoft's doc comments state that `FileAccessStore` adds file access tools, so 31 is in: **+5**.
- **The one-repository effect.** All five are in mafclaw (28/33 found today). dev-2 is reported as pooled recall and as the per-repository average (ADR-0014 O7, 18 repositories): pooled at most 133/146 = 0.9110; per-repository average from 0.7175 to at most 0.7259 (mafclaw's recall can rise from 28/33 to 33/33, and it is one repository of 18).
- **dev:** at most **+4**, the four C# fixture positives L0011 to L0014. R16 showed that today's code already finds the two Python positives L0052 and L0053: for a keyword tools option (`tool_keys`) any non-empty value already counts as tools, with no name, so the Python gap is only the names. The tree-sitter paths (`tool_paths`, such as `ChatOptions.Tools`) require a readable name, which is the C# gap. R16 also showed two of the negatives reported today, as false positives: L0015 (`new List<AITool>()`, tool `List`) and L0054 (`tools=list()`, tool `list`). F15 should remove both. (Corrected 2026-12-31 from "at most +6" after R16 and before any F15 code; the dev-2 and dev3 bounds are unchanged.)
- **Other dev-set code with these shapes** (searched 2026-12-31): the C# shapes (`FileAccessStore`, `Tools = [..`, `Tools = <call>`) occur only in mafclaw. mafclaw's negatives (chat wrappers, test paths) set no tools in these forms.
- **Main risk to precision:** a call that returns an empty list, or a local options variable whose tools member is empty, now counts as tools. An empty literal or a no-argument collection constructor does not.

## Fixtures (labelled before any F15 code runs)

These are in `bench/dev/csharp/` and `bench/dev/python/`, committed in `5b97b19` (relabel line R16) after the operator's "go".

- **Positives:**
  - `csharp/src/Workflow/ReviewAgents.cs` L0011: an expression-bodied `new LoggingChatClient(client).AsHarnessAgent(...)` with every built-in off and `Tools = workflow.CreateTools().ToList()`.
  - `csharp/src/DocsHelp/DocsAgent.cs` L0012: every built-in off, `Tools = [.. mcpTools.Cast<AITool>()]`.
  - `csharp/src/Finance/AgentBuilder.cs` L0013: `client.AsAIAgent(new ChatClientAgentOptions { ChatOptions = options.ChatOptions })`, where `options` is assigned a `HarnessAgentOptions` with `Tools = tools` earlier in the same method.
  - `csharp/src/Files/FileAgent.cs` L0014: every built-in off, no `Tools`, `FileAccessStore = new FileSystemAgentFileStore(workingDirectory)`.
  - `python/toolsets/registry_agent.py` L0052: OpenAI Agents SDK, `tools=registry.load().enabled()`.
  - `python/toolsets/toolkit_agent.py` L0053: pydantic-ai, `tools=[*toolkit.get_tools()]`.
- **Negatives that must stay negative:**
  - `csharp/src/Chat/PlainChat.cs` L0015: every built-in off, `Tools = new List<AITool>()`.
  - `csharp/src/Chat/PlainChat.cs` L0016: every built-in off, `Tools = []`.
  - `csharp/src/Finance/SplitBuilder.cs` L0017: `client.AsAIAgent(new ChatClientAgentOptions { ChatOptions = opts.ChatOptions })`, where `opts` is a parameter whose only caller passes options without tools. A local named `opts` with tools is assigned in another method and must not be followed.
  - `python/toolsets/empty_tools.py` L0054: `Agent(..., tools=list())`.
  - `python/toolsets/empty_tools.py` L0055: `Agent(..., tools=[])`.
- In code, each negative is a test asserting no tools, with a break that makes it fail: reading a no-argument constructor as a tool (C# and Python), reading an empty literal as tools (C# and Python), and following a local across functions.
- Unit tests, also with breaks, cover: a collection constructor with elements still counts, and names its elements (C# `new List<AITool> { a, b }` and Python `list([a, b])` give tools `a` and `b`; a break that treats every constructor as empty must fail it, operator 2026-12-31); a call chain and a spread in C#, Python and TypeScript; a member of a local assigned after the call (not read); `FileAccessStore` set to `null` (no tools); `AIContextProviders` alone (no tools).

## Result (2026-12-31, scored on committed code `4d61273`, scoring runs 49 and 50)

| | Predicted (upper bound) | Actual |
|---|---|---|
| dev-2, pooled recall | +5 (to at most 133/146 = 0.9110) | +5 (128 to 133/146 = 0.9110): mafclaw L0015, L0022, L0029, L0031, L0040 |
| dev-2, per-repository average (18 repositories) | 0.7175 to at most 0.7259 | 0.7175 to 0.7259 (+0.0084) |
| dev3 | +0 | +0 (stays at 11/19 = 0.5789) |
| dev | +4 (L0011 to L0014) | +4 (75 to 79 of 84); false positives 3 to 1: L0015 and L0054 no longer reported; L0016, L0017 and L0055 stay negative |

- **The whole pooled dev-2 gain comes from one repository.** elbruno/mafclaw went from 28/33 to 33/33; no other dev-2 repository changed. Not transfer evidence; transfer is judged on draw #2.
- No stratum on any dev set lost F1, so the 0.02 rule is met.

### What the empty-collection change removed (operator, 2026-12-31)

Every finding on dev, dev-2, dev3 and author-dev was listed before and after the F15 code (the committed code before it, `6c4538b`, and `4d61273`), and the two lists were compared. These unscored scans read no labels; they are recorded here because they are not in the scoring-run log.

| Set | Finding that disappeared or lost a tool name | Label | True positive? |
|---|---|---|---|
| dev `csharp` | `src/Chat/PlainChat.cs:10`, tools `[List]`, disappeared | L0015, negative | No: it was a false positive |
| dev `python` | `toolsets/empty_tools.py:5`, tools `[list]`, disappeared | L0054, negative | No: it was a false positive |

- **No other finding disappeared, and no finding lost a tool name**, on any of the four sets. No true positive was lost.
- The only other changes are additions: the nine new findings above (four dev fixtures, five mafclaw labels), two names added to already-found Python fixtures (`load`, `get_tools`), and `file_access` added to two already-found mafclaw harness agents that set `FileAccessStore`.
- The author-holdout set is a holdout (CLAUDE.md §0.11), so it was not scanned for this list.

## Options considered

- **(a) Read call results, chains, spreads and same-function local members as tools in every language, empty collections as empty, and `FileAccessStore` from policy. Adopted (operator, 2026-12-31, all parts).**
- (b) Keep F15 as ADR-0040 wrote it (any receiver). Rejected: receivers already match, so it would change nothing; F15 would be recorded as dropped.
- (c) Count any non-empty tools value, whatever its form, as tools. Rejected: it adds no rule for empty collection constructors and would follow nothing across locals, so it is both wider and less exact than (a).

## Decision

Adopt (a) (operator, 2026-12-31). ADR-0040's P4 row gets a dated note correcting its cause. F15's code follows its label commit `5b97b19` and relabel line R16.

## Consequences

- The tree-sitter reader names call chains and spreads, reads a collection initializer's elements, treats no-argument collection constructors as empty, and records object literals assigned to locals per function. The Python reader reads spreads and treats `list()`, `tuple()` and `set()` as empty.
- One signature field for documented tool-adding options, with its schema.
- F15 is scored on committed code, with its own delta line, under the 0.02 rule. Its dev-2 result is reported as pooled recall and per-repository average, with the one-repository source stated.
- **The empty-collection change alters existing behaviour (operator, 2026-12-31).** F15's result lists separately every finding on the dev sets (dev, dev-2, dev3, author-dev) that disappears or loses a tool name because an empty constructor no longer counts, and says plainly whether any was a true positive. The author-holdout set is a holdout (§0.11), so no per-file result from it is listed.

## Sources

- ADR-0040 (P4, O5), ADR-0014 O7, ADR-0019 (built-ins off), ADR-0027 (the Python reader's value handling).
- The fetched dev-2 corpus at the five labelled lines, and the dev-2 and dev3 corpora searched for the shapes, 2026-12-31.
- Microsoft Agent Framework, `dotnet/src/Microsoft.Agents.AI.Harness/HarnessAgentOptions.cs` (`FileAccessStore`, `AIContextProviders`), https://github.com/microsoft/agent-framework/blob/ad780750a9ef4f39efcf28c93973100c6359ea79/dotnet/src/Microsoft.Agents.AI.Harness/HarnessAgentOptions.cs#L140-L147 and #L260-L270, accessed 2026-12-31.
- Microsoft Agent Framework, `dotnet/src/Microsoft.Agents.AI/Harness/FileAccess/FileAccessProvider.cs`, https://github.com/microsoft/agent-framework/blob/ad780750a9ef4f39efcf28c93973100c6359ea79/dotnet/src/Microsoft.Agents.AI/Harness/FileAccess/FileAccessProvider.cs#L18-L42, accessed 2026-12-31.

## Status

Accepted 2026-12-31.
