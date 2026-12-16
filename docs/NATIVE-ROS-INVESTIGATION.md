# Launcher / Native ROS investigation notes

**Status date:** 2026-12-16  
**Source repository:** `Freed1680/APKde`  
**Primary source of truth:** original `launcher.apk`  
**APK SHA-256:** `15812b0cc50b9d89e69caa744f9d881fdea812d1d66c08ef1f35fe9eae19bb80`

This document consolidates the current evidence about the launch-ticket path, server-host configuration, Native Engine ROS-related symbols, and the custom-server integration boundary. It is an investigation record, not an implementation specification. Do not treat unresolved endpoint names or protocol details as established facts.

## 1. Executive summary

1. The launcher obtains a game-launch ticket from the configured GWSC API and passes it to the Native Activity as `GTAV_LAUNCH_TOKEN`; the email is passed as `GTAV_LAUNCH_EMAIL`.
2. The configured host is currently reused for two distinct purposes:
   - GWSC API base URL: `https://<host>/gwsc/api...`
   - Native Engine argument: `-rosHost=<host>`
3. The custom Worker repository `Xddx1680/gwsc` currently demonstrates only the `/gwsc/api/` route and forwards those requests to the Supabase `gwsc_api` RPC. Its source does not demonstrate ROS transaction endpoints.
4. The Native Engine payload contains symbols for ROS multiplayer privilege checks, ROS geolocation, and game transaction HTTP tasks such as session start, heartbeat, session restart, catalog and balance.
5. Exact ROS endpoint paths, HTTP methods, request/response schemas, token expectations, and the runtime call path have **not** yet been recovered. Do not invent endpoints or change the Worker to guessed routes.
6. The Rockstar Online ban notice is a separate observed symptom. The current static evidence does not establish that a particular ROS request causes that screen, nor does it establish that the notice can or should be bypassed. This work concerns compatibility with a separately operated, authorized custom service.

## 2. Launcher-to-Native launch path

### 2.1 Host selection

Recovered from `LauncherActivity.smali`:

- `chosenServer()` reads `SharedPreferences` key `server`, trims the value, and treats a value equal to `gwsc.defaultHost` (case-insensitive) as empty/default.
- `serverHost()` returns `gwsc.defaultHost` when the selected host is empty; otherwise it returns the chosen custom host.
- The server settings dialog provides a host field and persists the custom host through the dialog callback.
- The dialog also exposes a self-signed-certificate option and a workaround option. Disabling certificate verification is not recommended.

### 2.2 GWSC API client

Recovered from `GwscClient.smali`:

- The API base URL is constructed as `https://<host>/gwsc/api...`.
- Requests use the launcher session bearer token.
- The Worker repository `Xddx1680/gwsc` routes `/gwsc/api/` to the Supabase RPC `gwsc_api`.
- The Worker source currently returns HTTP 404 for paths outside its `/gwsc/api/` route. No ROS route implementation has been demonstrated in that repository.

### 2.3 Game launch ticket and argument construction

Recovered from `LauncherActivity$98.smali`:

- The launcher receives the `/game-launch` response and validates the ticket string against a token-like character/length pattern.
- It constructs launch arguments including:
  - `-fuzzyBuild=<build-report>`
  - `-rosHost=<server-host>`
  - optional `-rlsslnocert` when the self-signed-certificate workaround is enabled
  - optional `-StraightIntoFreemode` when the online launch option is enabled
  - any additional configured argument suffix.
- It then calls the Native Activity launch path with the ticket as a separate value.

The ticket is not the same thing as the `buildReport`. The build report is generated from the build/certificate identity check and sent with the `/game-launch` request. The returned game-launch ticket is passed separately to the Native Activity.

### 2.4 Native Activity environment

Recovered from `GTAVNativeActivity.smali` around its `onCreate()` setup:

- Launch arguments are exported as `GTAV_EXTRA_ARGS`.
- The game-launch ticket is exported as `GTAV_LAUNCH_TOKEN`.
- The account email is exported as `GTAV_LAUNCH_EMAIL`.
- Other setup values include `GTAV_VULKAN_DRIVER`, `GTAV_GAME_DIR`, and `GTAV_USER_DIR`.
- Intent extras are removed after the environment values are set.

**Conclusion:** the game-launch ticket does reach the Native Activity environment. Previous uncertainty about whether the ticket was passed should be considered resolved by this Smali evidence. This does not yet prove which Native Engine function consumes it or how it is authenticated against a ROS service.

## 3. Native Engine ROS / multiplayer evidence

### 3.1 Payload identity

Recovered Build ID relationships:

| Payload | Matching packaged library | GNU Build ID |
|---|---|---|
| `assets/engine/e161.bin` | `libg161.so` | `40ee2db13beb1504dd8652e743153dff06e46a9d` |
| `assets/engine/e173.bin` | `libgtav.so` | `46cdde8e7217738c7749f76a787b5c74c9f4ef25` |

### 3.2 Relevant native symbols found in Ghidra ELF analysis

The following symbols are present in the native ELF analysis metadata:

- `network_commands::CommandHaveRosMultiplayerPriv`
- `lobby_commands::CommandLobbyAutoMultiplayerMenu`
- `rage::rlRosGetGeolocationInfoTask` methods, including task name, diagnostic channel and service method accessors
- `rage::rlRosHttpFilter::GetUserAgentString`
- `SessionStartGameTransactionHttpTask` service endpoint / task metadata methods
- `HeartBeatGameTransactionHttpTask` service endpoint / task metadata methods
- `SessionRestartGameTransactionHttpTask` service endpoint / task metadata methods
- `GetCatalogGameTransactionHttpTask` service endpoint / task metadata methods
- `GetBalanceGameTransactionHttpTask` service endpoint / task metadata methods
- `GameTransactionBaseHttpTask` methods for server app name, service name, HTTP verb, HTTPS use and SSL context
- `UsesGSToken` methods on several transaction task classes
- `GameTransactionSessionMgr` methods including `TriggerSessionStart` and `TriggerSessionRefresh`

These names are strong evidence that the payload includes ROS-related multiplayer and HTTP transaction code. They are **not** evidence by themselves that each task is reached in the user's current launch mode, nor do they disclose the actual URL, HTTP verb, payload schema or server-side validation rules.

### 3.3 Native entrypoint index

From the e173 function index:

| Function | e173 ELF virtual address | Size |
|---|---:|---:|
| `gtavAndroidEngineMain` | `0x007ea064` | 5,148 bytes |
| `AppendArguments` | `0x007eba64` | 1,084 bytes |
| `ANativeActivity_onCreate` | `0x007ed1c4` | 2,820 bytes |

The addresses are ELF virtual addresses, not file offsets. The mapped JNI exports and Android entrypoints have matching sizes between e161/e173, and the mapped e173 addresses are e161 + `0x6220` for that mapped group only. Do not apply that delta globally without pairwise evidence.

### 3.4 String-search limitations

Earlier broad pseudocode searches did not find literal matches for several terms. A later targeted extraction (Actions run `49758551557`, artifact `16979778335`) did recover `rosHost` and `rlrosdomainenv` in the e161 initializer `FUN_0316f4c4` (ELF VA `0x0316f4c4`). The initializer assigns the literal names `rosHost` at `DAT_047b0048` and `rlrosdomainenv` at `DAT_0479c3c8`, alongside `fuzzyBuild` registration state. This establishes that both names are part of a native option/configuration registration structure. It does not yet reveal the option parser's consumer, defaults, whether `rlrosdomainenv` is a command-line option or nested configuration field, or any write into `rlRosServiceAccessTokenStore`. `GTAV_LAUNCH_TOKEN` remains unlocated in the native consumer path. This does **not** prove that the engine ignores these values: strings may be transformed, parsed by another component, or consumed indirectly.

Searches of the native ELF analysis metadata for literal endpoint fragments such as `/gta5`, `/ros`, `session/start`, and selected ROS/cloud host fragments did not reveal endpoint paths. The metadata is primarily a symbol/function analysis index, not a complete endpoint map.


### 3.5 Follow-up inspection of AnalysisReport #28

Additional inspection of artifact `16961146941` established the following:

- `AnalysisReport.zip` contains 57 files and approximately 416 MB unpacked. The native ELF inventory is `native/native-elf-analysis.json` (about 765 KB); the symbol-only summary is not a complete native string dump.
- The inventory covers 15 shared libraries. For the two main game payload libraries, the recorded string extraction is explicitly truncated: `libg161.so` captured 3,000 of 16,136 strings, and `libgtav.so` captured 3,000 of 16,395 strings. Consequently, a no-hit search in this JSON cannot establish that a URL or route constant is absent from either engine binary.
- Follow-up source inspection located the truncation in `scripts/native_elf_analysis.py`: it sliced `strings` output to the first 3,000 entries. That cap has now been raised to 25,000 (commit `5760df4`), which should include all strings observed in the current two engine companion libraries. **This change has not yet been run against the APK**, so no new full string dump is claimed.
- Searches of the available inventory for `http://`, `/services/`, `/api/`, `/session`, `/multiplayer`, `prod.ros`, `ros.`, and related endpoint fragments did not reveal service URLs or route constants. The `https://` matches were Android compiler/toolchain provenance strings, not game service URLs.
- `socialclub` matches in the symbol metadata refer to Social Club menu/photo-related functions; they do not identify a ROS host or endpoint.
- `native-report.json` did not contain the transaction-task names or endpoint method names searched in this follow-up. The useful transaction-task names remain in the ELF/Ghidra symbol metadata, not a recovered endpoint map.

**Interpretation at the time of this first inspection:** the available snapshot supported the existence of transaction-task classes but did not expose their implementations or endpoint values. The string-truncation limitation described here was subsequently resolved by the complete extraction in §3.6; endpoint absence is still not proven because URLs may be assembled dynamically or supplied by another component.

### 3.6 Complete string extraction and additional ROS findings

A focused workflow re-ran `scripts/native_elf_analysis.py` against the existing `ModifiedProject` artifact (no Ghidra pass and no APK rebuild). The workflow validated complete string capture for both target libraries:

| Library | Strings found | Captured | Truncated |
|---|---:|---:|---|
| `libg161.so` | 16,136 | 16,136 | No |
| `libgtav.so` | 16,395 | 16,395 | No |

The resulting `NativeStringDump` artifact is `16972648479` (workflow run `49743687628`). Strings are exported into per-library text chunks to support targeted searches.

New symbol/string evidence from the complete e161/e173 companion-library string sets:

- Script wrapper names include `NETWORK_HAVE_ROS_CREATE_TICKET_PRIV`, `NETWORK_HAVE_ROS_MULTIPLAYER_PRIV`, `NETWORK_HAVE_ROS_LEADERBOARD_WRITE_PRIV`, `NETWORK_HAVE_ROS_BANNED_PRIV`, and `NETWORK_HAVE_ROS_SOCIAL_CLUB_PRIV`.
- `rage::rlRosServiceAccessTokenStore::GetAccessInfoForService` is present, together with an `InvalidAccessInfo` static object. This is evidence of a service-scoped ROS access-token store, but it does not disclose how the ticket from `GTAV_LAUNCH_TOKEN` maps into that store.
- `UsesGSToken` methods are present on `HeartBeatGameTransactionHttpTask`, `BaseSessionGameTransactionHttpTask`, `GetCatalogGameTransactionHttpTask`, and `GetBalanceGameTransactionHttpTask`.
- `GameTransactionBaseHttpTask` exposes `UseHttps` and `GetSslCtx` methods.
- Session and transaction task symbols include `ProcessSuccess` handlers that consume `rage::RsonReader`; serialization methods include `Serialize(rage::RsonWriter&)`. This indicates an RSON-based request/response processing layer.
- A template instantiation for `rlTaskBase::Configure<HeartBeatGameTransactionHttpTask>` includes `SessionStartResponseData` and `TelemetryNonce` in its type signature. This suggests the heartbeat task is configured with session-start response data/telemetry state, but the exact fields and runtime sequence remain unverified.

The full string search still found no service URL or obvious route constants: no `http://`, no game-service `https://` URLs (the HTTPS hits are compiler provenance), and no `/services/`, `/api/`, `/session`, `session/start`, `prod.ros`, `ros.` or `rosHost` strings in the 15-library inventory. The endpoint search is now materially stronger for the two main game companion libraries because their string lists are complete, but it is not a proof that no endpoint is assembled dynamically or stored in a different binary/resource.

**Important interpretation:** `NETWORK_HAVE_ROS_BANNED_PRIV` is a named game privilege query, not proof that the user's account is banned or that it caused the displayed ban notice. No request/response or UI call chain has been traced from this symbol to that notice. Do not patch or suppress the privilege result; continue with legitimate service compatibility and authorization behavior.
## 4. Backend integration boundary

Current configuration in the inspected branch:

```properties
SERVER_HOST=gwsc.ytpm123q.workers.dev
WEB_URL=https://roscaelifer.thevakhovske.eu.org/
SELF_SIGNED_CERT=1
```

The same `SERVER_HOST` is currently used by the launcher both for GWSC API requests and as the value of `-rosHost`.

This creates an important architectural concern:


### 3.7 Recovered transaction endpoint operation names (e173)

The first successful targeted pseudocode extraction (workflow run `49744244795`, artifact `16973408769`) exposed concrete return values from the `GetServiceEndpoint()` overrides in `libgtav.so` / e173:

| Native transaction task | `GetServiceEndpoint()` return value | Confidence |
|---|---|---|
| `SessionStartGameTransactionHttpTask` | `SessionStart` | Direct decompiler pseudocode |
| `SessionRestartGameTransactionHttpTask` | `SessionRestart` | Direct decompiler pseudocode |
| `HeartBeatGameTransactionHttpTask` | `UpdateData` | Direct decompiler pseudocode |
| `GetCatalogGameTransactionHttpTask` | `GetCatalog` | Direct decompiler pseudocode |
| `GetBalanceGameTransactionHttpTask` | `GetBalance` | Direct decompiler pseudocode |

These are **operation-name path components**, not complete URLs. The common service name, base path, HTTP verb, server app name, and final URL construction still need to be recovered from `GameTransactionBaseHttpTask` / `NULLGameTransactionHttpTask` and the caller that assembles the request. Do not deploy these bare operation names as public routes without confirming the complete path and protocol.

The same pseudocode extraction confirms the engine's `NULLGameTransactionHttpTask::GetSslCtx()` returns a global SSL context pointer. That does not establish whether certificate verification is enabled/disabled or whether the game transaction tasks use the same SSL context; TLS behavior remains to be traced.

The expanded extraction completed successfully (workflow run `49744511734`, artifact `16973706819`). It recovered the service name, server-app name, service-path builder and numeric HTTP verb documented in §§3.8–3.9. It did not recover a `UseHttps()` implementation or a `UsesGSToken()` body in the selected excerpts; the method names remain evidenced by ELF symbols, while their runtime values/behavior are still unknown.
- GWSC authentication/game-launch API and Native Engine ROS transaction services are distinct interfaces.

### 3.8 Recovered GameTransactions service path and host lookup (e173)

The expanded pseudocode extraction (workflow run `49744511734`, artifact `16973706819`) reveals additional concrete behavior:

- `GameTransactionBaseHttpTask::GetServiceName()` returns `GameTransactions.asmx`.
- `GameTransactionBaseHttpTask::GetServerAppName()` returns `GamePlayServices`.
- `GameTransactionBaseHttpTask::ContentType()` returns `Content-Type: application/text\\r\\n`.
- `GameTransactionBaseHttpTask::GetServicePath(char*, unsigned int)` formats a path using the template `%s/%d/%s/%s/%s`. Its inputs include a global string at `DAT_047e51c0`, a 32-bit value at offset `+0x10`, and three virtual-method return values (vtable offsets `0x90`, `0xa0`, and `0x88`). The pseudocode excerpt alone does not safely identify every virtual slot's semantic name, so this note does not assign the returned components speculatively.
- `GameTransactionBaseHttpTask::GetUrlHostName()` consults `rage::rlRosServiceAccessTokenStore::GetAccessInfoForService(int)` using a per-task service index (`this + 0x7c0`). It copies a hostname only when the access-info structure passes internal validity checks; otherwise it returns no host. This is direct evidence that the transaction host is tied to service-scoped ROS access information. It is not yet proof that the `-rosHost` argument directly populates this store.
- `NULLGameTransactionHttpTask::GetServicePath()` constructs the literal `gametransactions/null`; this is a distinct NULL-task path and must not be confused with the normal GameTransactions service path.
- `GameTransactionBaseHttpTask::Configure()` stores the service index, serializes task data through `RsonWriter`, obtains SSL context state, and invokes virtual configuration/URL-related methods. This is consistent with the RSON transaction protocol found in §3.6.
- The e173 Ghidra pseudocode shows a startup routine calling `getenv("GTAV_EXTRA_ARGS")` and passing the result to `(anonymous namespace)::AppendArguments(char const*, vector<string>&)` at `0x007eba64`. The helper ignores null/empty input, tokenizes whitespace/control separators, skips `#` comments through newline, and tracks double-quote grouping. **Cross-check caveat:** the complete NativeStringDump contains `GTAV_EXTRA_ARGS` in `libs61.so` and `libshv.so`, but not in the extracted `libgtav.so` string inventory (16,395/16,395 strings). Until the Ghidra data reference and exact binary provenance are reconciled, treat this as a strong pseudocode lead rather than a fully closed proof that `libgtav.so` reads that environment key. It does not prove a `-rosHost` handler or that the option populates `rlRosServiceAccessTokenStore`.

**Important architecture update:** the native transaction subsystem is not simply posting to `https://<rosHost>/<operation>`. It has a service-scoped hostname lookup, a GameTransactions service name, a server-app name, a versioned multi-component service path, and task-specific operation names. The full final URL still requires identifying the three virtual components and the global prefix/version values, then tracing how service access info is populated from the launch flow.

### 3.8 Native option registration: `rosHost` (e161)

Targeted extraction of the full initializer context found `FUN_0316f4c4` at ELF VA `0x0316f4c4`. In its pseudocode, the initializer assigns `DAT_047b0048 = "rosHost"` and `DAT_0479c3c8 = "rlrosdomainenv"`. Nearby setup assigns `DAT_047b0060 = &DAT_0479c3c8`, then links the `rosHost` descriptor into the global option-registration chain via `DAT_03f763b0 = &DAT_047b0048`. The same chain is used immediately beforehand for `fuzzyBuild`, and an earlier entry registers `rlsslnocert`. This supports that `rosHost` is a structured native option descriptor with an associated `rlrosdomainenv` descriptor/reference, rather than a string-only occurrence.

The descriptor layout is a linked list, not a nested field: `rosHost` occupies the node at `0x047b0048`; its next pointer at `0x047b0060` points to a second node at `0x0479c3c8` named `rlrosdomainenv`; that node's next pointer at `0x0479c3e0` points to the previous `fuzzyBuild` node. The `rosHost` node's value slot at `0x047b0050` and the `rlrosdomainenv` node's value slot at `0x0479c3d0` are initialized to null. Both nodes are therefore separate entries in the same global option-registration chain.

The option-list consumer is now recovered from direct e161 pseudocode: `FUN_02926054` (ELF VA `0x02926054`) reads `DAT_03f763b0` and traverses each linked node through its next-pointer field. For option nodes with the string-value form (`node[2] == 0`), it compares the option name case-insensitively and writes the parsed value pointer to `node[1]`. It accepts `-name=value` and `-name value`; it also handles a `no`-prefixed boolean form. The function supports `@response-file` input and falls back to `commandline.txt` when a response-file argument is not opened; its response-file tokenizer handles quoted spans and comment markers. This establishes that `rosHost` is registered in, and processed by, the engine's generic command-line option parser.

The option-value XREF follow-up completed in run #7 (`49815184636`), artifact `GhidraOptionXrefs` (`17008926333`). The `rosHost` value slot `DAT_047b0050` has direct reads in `rlInit`, `CreateCompleteUrl`, `CreateUrl`, `FUN_02d8c014`, and `FUN_02d87508`. This proves the parsed `-rosHost` value is consumed by the RAGE cloud/URL initialization path, not merely registered and parsed.

In `rlInit`, when the ROS environment check passes and `DAT_047b0050` is non-null/non-empty while the override gate `DAT_047affd8` is zero, the engine follows `FUN_02d21dfc()`; otherwise it follows the default path `FUN_02d21f40()`. The direct pseudocode does not yet establish the exact internals of those two helpers. Both `CreateCompleteUrl` and `CreateUrl` use `DAT_047b0050` as the host and fall back to the literal `roscaelifer.thevakhovske.eu.org` when the value is null/empty. `CreateCompleteUrl` builds an HTTPS URL containing the title ID and `cloudservices` path components. Thus `-rosHost` is confirmed as a host override for this RAGE cloud URL path; it is not yet proven that every GameTransactions task uses this same path.

The `rlrosdomainenv` value slot `DAT_0479c3d0` is read by `FUN_02d4b198`. The function recognizes exactly `rage`, `dev`, `cert`, `prod`, `cert2`, and `ci-rage`, mapping them to internal constants; null or an unrecognized value leaves the cached default `DAT_0338c110` in place. `rlInit` calls this selector and maps its result into `DAT_0338c0cc`. The exact human-readable meaning of each internal constant and the default remains to be identified.

Still unknown: whether the custom host selected by this path is also copied into `rlRosServiceAccessTokenStore` and used by `GameTransactionBaseHttpTask::GetUrlHostName()`, which separately reads service-scoped access info. The next step is to inspect `FUN_02d21dfc`, `FUN_02d21f40`, and the consumer of `DAT_0338c0cc`, then correlate that flow with the service access-info store. Do not yet claim that every ROS transaction endpoint is overridden by `-rosHost`.

The expanded extraction artifacts are generated from e173/e161 pseudocode. For the option-registration finding, use `ROSFunctionPseudocode` artifact `17003339537` from Actions run `49805978308`; the relevant e161 context is `FUN_0316f4c4` at ELF VA `0x0316f4c4` (around pseudocode lines 5,995,793–5,995,849). Run #8 also searched the extracted e161 pseudocode for named parser candidates (`ParseArgs`, `ParseOption`, `ProcessCommandLine`, `FindOption`, `OptionRegistry`, `RegisterOption`, etc.). No matching named functions were recovered in the selected excerpts. This is a negative result for that targeted extraction only: it does not establish that the parser is absent, because it may be anonymous, inlined, represented by indirect calls, or outside the selected function contexts.

The focused XREF workflow completed successfully in run `49813740442`, artifact `GhidraOptionXrefs` (`17006174585`); the targeted parser decompilation completed successfully in run `49814785830`, artifact `GhidraOptionXrefs` (`17009810766`). The e161 XREF table confirms:
- `DAT_047b0048` (`rosHost`) has two incoming references, both in `_INIT_126` at `0x02d531cc` and `0x02d531f0`.
- `DAT_047b0060` has one incoming reference in `_INIT_126` at `0x02d531e4`.
- `DAT_0479c3c8` (`rlrosdomainenv`) has two incoming references in `_INIT_126` at `0x02d531bc` and `0x02d531e4`.
- `DAT_03f763b0`, the option-list head, has 79 incoming references. Most are global/static initialization references; three READ references at `0x0292663c`, `0x029267d4`, and `0x02926834` are contained by `FUN_02926054` at ELF VA `0x02926054`.

This narrows the next parser investigation to `FUN_02926054`, a runtime function that reads the option-list head. It is a strong candidate for the list traversal/consumer, not yet proven to be the full command-line parser. The current exporter decompiles only this function to avoid processing all 79 XREF owners. Corrected e161-only scope remains deliberate: the `0x6220` delta documented for selected JNI/entrypoint functions is not evidence that these data-global addresses have the same delta in e173, so e173 XREFs are withheld until its initializer/global addresses are independently recovered. Earlier exploratory runs `49808973947` and `49813631804` must not be used to infer e173 global addresses. The e173 transaction excerpts remain the source for the `GetServiceEndpoint()` values listed in §3.7.
- The current Worker source proves the GWSC API forwarding path, but does not prove it implements the ROS service contract expected by the Native Engine.
- Therefore, a single host value may be insufficient unless the Worker is deliberately extended to proxy/implement both protocols.

**Likely architecture to evaluate (not yet implemented):**

- `GWSC_API_HOST`: launcher login, session and game-launch ticket API.
- `ROS_SERVICE_HOST`: the separately operated ROS-compatible service passed to the Native Engine via `-rosHost`.

Keep these as separate configuration values unless subsequent source/runtime evidence proves a single gateway correctly serves both protocols. Preserve backwards compatibility when designing any configuration migration.

## 5. Build identity / integrity check context


### 3.9 Additional HTTP metadata from e161

The expanded e161 pseudocode output in artifact `16973706819` contains:

- `GameTransactionBaseHttpTask::GetHttpVerb()` returns the integer `2`. The decompilation does not identify the enum mapping, so this is recorded as numeric value only; do not label it GET or POST without tracing the HTTP layer's enum conversion.
- `GameTransactionBaseHttpTask::ContentType()` returns `Content-Type: application/text` followed by CRLF.
- The common service metadata remains `GameTransactions.asmx` and `GamePlayServices` as recorded in §3.8.

The `GetHttpVerb()` implementation was observed in e161 output, not independently confirmed in e173 in this extraction. No HTTP verb semantics or TLS-verification policy are inferred from the numeric return value.
The launcher integrity verifier in the inspected source checks the packaged native-library set and signing certificate identity. The expected certificate fingerprint found in the decompiled verifier was:

`28b054bc29f9c9ed2810587edee67a3e19df31f5c9c11bf117224903f5096b0b`

The expected native library names included:

- `libgtav.so`
- `libfzvulkan.so`
- `libhook_impl.so`
- `libmain_hook.so`
- `libfile_redirect_hook.so`
- `libgsl_alloc_hook.so`

The verifier's build identity report is separate from the game-launch ticket. Any custom-signing changes must preserve native library integrity checks and must be validated against the exact packaged APK. Do not treat a successful launcher start as proof that all Native Engine network services are compatible.

## 6. Evidence status matrix

| Question | Current status | Evidence / limitation |
|---|---|---|
| Does launcher choose a configurable host? | **Recovered** | `chosenServer()`, `serverHost()`, preferences and dialog Smali |
| Is that host used for GWSC API? | **Recovered** | `GwscClient.smali` constructs `https://host/gwsc/api...` |
| Is the same host passed as `-rosHost`? | **Recovered** | `LauncherActivity$98.smali` argument construction |
| Does game-launch ticket reach Native Activity? | **Recovered** | `GTAV_LAUNCH_TOKEN` environment setup in `GTAVNativeActivity.smali` |
| Does native payload contain ROS/multiplayer transaction code? | **Recovered at symbol level** | Native ELF/Ghidra symbol metadata |
| Does e173 pseudocode show `GTAV_EXTRA_ARGS` passed to `AppendArguments`? | **Provisional** | Direct decompiler pseudocode, but the literal appears in `libs61.so` / `libshv.so` string inventories and is absent from the complete `libgtav.so` inventory; reconcile data reference/provenance |
| Does `AppendArguments` prove `-rosHost` populates ROS Access Info? | **Unknown** | Parser is recovered, but option consumer/store population is not |
| Which function consumes `GTAV_LAUNCH_TOKEN`? | **Unknown** | Runtime/data-flow consumer not yet traced |
| Exact ROS endpoint paths and methods? | **Unknown** | No reliable endpoint constants/schema recovered |
| ROS request/response schemas and token rules? | **Unknown** | Requires function-body/data-flow or authorized service protocol evidence |
| Does a particular ROS response cause the observed ban notice? | **Unknown** | No causal request/response trace |
| Does current Worker implement ROS? | **Not demonstrated; current source indicates no** | Worker routes `/gwsc/api/`; other paths return 404 |

## 7. Next investigation steps

1. Use the complete `NativeStringDump` artifact `16972648479` (run `49743687628`) as the current static-string baseline; both target companion libraries passed the no-truncation check.
2. First completed XREF export: workflow run `49813740442`, artifact `17006174585`. `option-xrefs.tsv` confirms two references to `047b0048` and two to `0479c3c8`, all inside `_INIT_126`, plus one write to `047b0060` in that initializer. The global option-list head `03f763b0` has 79 incoming references across initializer functions; three READ references occur inside `FUN_02926054` at `0x0292663c`, `0x029267d4`, and `0x02926834`. This is the first concrete non-initializer candidate for the option-list consumer, but XREFs alone do not prove it parses `rosHost` or writes ROS Access Info. Follow-up workflow run `49814355553` decompiles functions referencing the list head; inspect its artifact before assigning semantics. Reconcile the `GTAV_EXTRA_ARGS` data reference against the exact e173 input binary before treating the environment-variable lead as closed.
3. Trace references to `GTAV_LAUNCH_TOKEN` and determine whether/how it is associated with service-scoped ROS access information; do not assume it is itself a GSToken.
4. Map the three `GetServicePath()` virtual slots and recover the global path prefix/version values.
5. Trace `UseHttps()` / `UsesGSToken()` implementations and map `GetHttpVerb()` value `2` through the HTTP layer enum conversion.
4. Determine how the launcher game-launch ticket is exchanged for or associated with the service-scoped ROS/GSToken access info; do not assume the launcher ticket is itself a GSToken.
5. Inspect smaller AnalysisReport files for relocations, imports, cross-references or function-level data that can connect the transaction-task symbols to constants.
6. Compare e161/e173 function bodies and data references before assigning common semantics or offsets.
7. Obtain the custom service's own documented API contract or inspect its implementation. Do not infer routes from mangled C++ symbol names.
8. Only after endpoint paths, methods, TLS requirements and request/response schemas are evidenced, design the separate ROS host configuration and implement a compatible service adapter.
9. Validate with a test account and authorized private service. Keep account restrictions and official-service enforcement separate from private-service compatibility testing.

## 8. Provenance / artifacts


- Original APK: `launcher.apk`, SHA-256 recorded at the top of this document.
- Native recovery workspace: `native-reconstruction/README.md`, `RECOVERY-STATUS.md`, `ENGINE-ENTRYPOINTS.md`, and `engine-jni-map.tsv`.
- Ghidra AnalysisReport run #28: artifact `16961146941`, run `49700042302`, commit `6305ea3`.
- Complete native ELF string inventory: artifact `16972648479`, workflow run `49743687628`, commit `1a02236`; extraction code and focused workflow are in `scripts/native_elf_analysis.py` and `.github/workflows/native-string-dump.yml`.
- Relevant engine function index addresses: e173 function index in the above AnalysisReport.
- Launcher host selection: `LauncherActivity.smali`, methods `chosenServer()` and `serverHost()`.
- Launch arguments and ticket: `LauncherActivity$98.smali`.
- Native Activity environment setup: `GTAVNativeActivity.smali`, `onCreate()`.
- GWSC API client: `GwscClient.smali`.
- Worker implementation: `Xddx1680/gwsc`, `src/index.js`.

All Ghidra pseudocode is decompiler output, not original C/C++ source. Keep the recovered / reconstructed / unknown distinction in all future notes.
