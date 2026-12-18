# Launcher / Native ROS investigation notes

**Status date:** 2026-12-16  
**Source repository:** `Freed1680/APKde`  
**Primary source of truth:** latest original `launcherV2.apk`; `launcher.apk` is legacy/reference only.  
**APK SHA-256:** `496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744`

This document consolidates the current evidence about the launch-ticket path, server-host configuration, Native Engine ROS-related symbols, and the custom-server integration boundary. It is an investigation record, not an implementation specification. Do not treat unresolved endpoint names or protocol details as established facts.

## 1. Executive summary

1. The launcher obtains a game-launch ticket from the configured GWSC API and passes it to the Native Activity as `GTAV_LAUNCH_TOKEN`; the email is passed as `GTAV_LAUNCH_EMAIL`.
2. The configured host is currently reused for two distinct purposes:
   - GWSC API base URL: `https://<host>/gwsc/api...`
   - Native Engine argument: `-rosHost=<host>`
3. The custom Worker repository `Xddx1680/gwsc` currently demonstrates only the `/gwsc/api/` route and forwards those requests to the Supabase `gwsc_api` RPC. Its source does not demonstrate ROS transaction endpoints.
4. The Native Engine payload contains symbols for ROS multiplayer privilege checks, ROS geolocation, and game transaction HTTP tasks such as session start, heartbeat, session restart, catalog and balance.
5. Exact ROS endpoint paths, HTTP methods, request/response schemas, token expectations, and the runtime call path have **not** yet been recovered. Do not invent endpoints or change the Worker to guessed routes.
6. This work concerns compatibility with a separately operated, authorized custom service.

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

A prior expanded extraction also identified `FUN_0316f4c4` at ELF VA `0x0316f4c4` as an option-registration-related context. The focused direct XREF and initializer evidence below is the authoritative source for the concrete option-node addresses and parser path.

For e161, `_INIT_126` at `0x02d515ec` initializes the linked option nodes: `rosHost` at `0x047b0048`, value slot `0x047b0050`, next pointer `0x047b0060`; and `rlrosdomainenv` at `0x0479c3c8`, value slot `0x0479c3d0`, next pointer `0x0479c3e0`. The `rosHost` node points to the `rlrosdomainenv` node, which points to the prior `fuzzyBuild` node. The list head is `DAT_03f763b0). Both value slots are initialized to null.

The option-list consumer is recovered from direct e161 pseudocode: `FUN_02926054` at ELF VA `0x02926054` reads `DAT_03f763b0` and traverses each linked node through its next-pointer field. For string-form nodes (`node[2] == 0`), it compares option names case-insensitively and writes the parsed value pointer to `node[1]`. It accepts `-name=value` and `-name value`, handles a `no`-prefixed boolean form, supports `@response-file` input, and falls back to `commandline.txt` when a response-file argument is not opened. The tokenizer handles quoted spans and comment markers.

The e161 option-value XREF artifact `17008926333` (run #7, `49815184636`) identifies direct reads of `DAT_047b0050` in `rlInit`, `CreateCompleteUrl`, `CreateUrl`, `FUN_02d8c014`, and `FUN_02d87508`. In `rlInit`, a non-empty custom host with override gate `DAT_047affd8 == 0` selects `FUN_02d21dfc()`; otherwise it selects `FUN_02d21f40()`. Their direct pseudocode is in artifact `17007723493` (`ros-host-init-helpers.c`): both acquire the same optional mutex, check the same readiness flag, obtain a thread-local interface, allocate a 4-byte/eight-aligned object, and pass it to `FUN_02e7bbd0`; the distinguishing constants are `0x10303` and `0x1010303`, and the resulting objects receive different low flag bits. The decompiler output does not identify the object's type or network semantics, so do not label these as a connection, token, or certificate operation yet. `rlInit` stores the selected helper result in `DAT_0479c3b8`, then passes it to `FUN_02e7d008` while processing a fixed 0x3d2a-byte data region. On a failed initialization/read path it calls `FUN_02e7ce7c()`. `CreateCompleteUrl` and `CreateUrl` use the parsed host and fall back to `roscaelifer.thevakhovske.eu.org` when null/empty. `CreateCompleteUrl` constructs an HTTPS URL with title-ID and `cloudservices` components. This proves `-rosHost` affects the RAGE cloud URL path, but does not yet prove every GameTransactions task uses the same path.

The e161 `rlrosdomainenv` value slot `DAT_0479c3d0` is read by `FUN_02d4b198`, which recognizes `rage`, `dev`, `cert`, `prod`, `cert2`, and `ci-rage`, mapping them to internal constants. Null or unrecognized values leave cached default `DAT_0338c110`; `rlInit` maps the selector result into `DAT_0338c0cc`. The human-readable meaning of the constants/default remains unknown.

Cross-version e173 discovery is now grounded independently. Run #8 (`49815939957`), artifact `17009507959`, found the exact strings `rlrosdomainenv` at `0x0014e563` and `rosHost` at `0x0014f7c8`. Its direct `_INIT_126` pseudocode at `0x02d72408` initializes `DAT_047d17c8 = "rlrosdomainenv"`, value slot `DAT_047d17d0`, next pointer `DAT_047d17e0`; and `DAT_047e5448 = "rosHost"`, value slot `DAT_047e5450`, next pointer `DAT_047e5460`. The e173 list head is `DAT_03fa5ab0`. These are independently recovered e173 addresses, not values inferred from the e161 `0x6220` code delta. The updated cross-version XREF export completed in run #9 (`49816615255`), artifact `17007723493`: it confirms direct reads of `DAT_047e5450` in `rlInit` (`0x02d648e0`), `CreateCompleteUrl` (`0x02dc5bf0`), `CreateUrl` (`0x02dc5468`), `FUN_02da8324`, and `FUN_02dace30`; it also exports the value-slot and list-head references. The e173 `_INIT_126` XREF shows the `rosHost` node linked to the `rlrosdomainenv` node and then to `fuzzyBuild`. The e173 initializer is very large and two secondary initializer decompilations timed out/overflowed, but the relevant option-node/value-slot XREF export completed.

Still unknown: whether the custom host selected by this path is copied into `rlRosServiceAccessTokenStore` and used by `GameTransactionBaseHttpTask::GetUrlHostName()`, which separately reads service-scoped access info. The helper bodies are now extracted, but their internal object type/semantics and the downstream consumer of `DAT_0479c3b8` remain unresolved. The next steps are to export XREFs/readers for `DAT_0479c3b8` and the independently recovered e173 equivalent, inspect the consumer of `DAT_0338c0cc`, and trace any connection to the service-access store. Do not yet claim that every ROS transaction endpoint is overridden by `-rosHost`.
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
| Does `-rosHost` affect RAGE cloud URL construction? | **Recovered** | e161/e173 `CreateCompleteUrl` and `CreateUrl` read their respective `rosHost` value slots and fall back to the default host |\n| Does `-rosHost` populate `rlRosServiceAccessTokenStore` for GameTransactions? | **Unknown** | Service-scoped host lookup is recovered, but no data-flow link from `rosHost` or `DAT_0479c3b8` into that store is proven |
| Which function consumes `GTAV_LAUNCH_TOKEN`? | **Unknown** | Runtime/data-flow consumer not yet traced |
| Exact ROS endpoint paths and methods? | **Unknown** | No reliable endpoint constants/schema recovered |
| ROS request/response schemas and token rules? | **Unknown** | Requires function-body/data-flow or authorized service protocol evidence |
| Does a particular ROS response cause the observed ban notice? | **Unknown** | No causal request/response trace |
| Does current Worker implement ROS? | **Not demonstrated; current source indicates no** | Worker routes `/gwsc/api/`; other paths return 404 |

## 7. Next investigation steps

1. Use the complete `NativeStringDump` artifact `16972648479` (run `49743687628`) as the current static-string baseline; both target companion libraries passed the no-truncation check.
2. First completed XREF export: workflow run `49813740442`, artifact `17006174585`. `option-xrefs.tsv` confirms two references to `047b0048` and two to `0479c3c8`, all inside `_INIT_126`, plus one write to `047b0060` in that initializer. The global option-list head `03f763b0` has 79 incoming references across initializer functions; three READ references occur inside `FUN_02926054` at `0x0292663c`, `0x029267d4`, and `0x02926834`. This is the first concrete non-initializer candidate for the option-list consumer, but XREFs alone do not prove it parses `rosHost` or writes ROS Access Info. Follow-up workflow run `49814355553` decompiles functions referencing the list head; inspect its artifact before assigning semantics. Reconcile the `GTAV_EXTRA_ARGS` data reference against the exact e173 input binary before treating the environment-variable lead as closed.
3. Export direct XREFs/readers for e161 helper-result global `DAT_0479c3b8` and independently locate the e173 equivalent from `rlInit`; follow these into any shared access-info/token-store routines. Do not infer the e173 address by applying the e161 code delta.\n4. Trace references to `GTAV_LAUNCH_TOKEN` and determine whether/how it is associated with service-scoped ROS access information; do not assume it is itself a GSToken.
5. Map the three `GetServicePath()` virtual slots and recover the global path prefix/version values.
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

## 9. Direct option-parser and rosHost consumer evidence (e161/e173, 2026-12-16)

Ghidra workflow run #12 (`49827616143`), artifact `17014946561`, completed successfully and exported `option-xref-functions.c` for both engine payloads. The corrected exporter directly decompiled e161 `FUN_02926054` at `0x02926054`; its log records `DECOMPILE_OK` and the artifact contains the full pseudocode.

### 9.1 `FUN_02926054` is the option parser

The decompiled function reads the global list head `DAT_03f763b0` and iterates nodes using the next pointer at `node[3]`. For string-option nodes (`node[2] == 0`), it compares the command-line token against the descriptor name case-insensitively, recognizes `-name=value` and `-name value`, and stores the selected value pointer at `node[1]`. It also contains handling for `no`-prefixed forms, quoted arguments, `@response-file` input, and `commandline.txt` fallback. This is direct evidence that the registered `rosHost` node is consumed by the native option parser; it is not merely a registered string with no consumer.

The initializer evidence in the same artifact confirms the e161 `rosHost` descriptor at `DAT_047b0048`, its value slot `DAT_047b0050`, and next pointer `DAT_047b0060`; `rlrosdomainenv` is at `DAT_0479c3c8`, with value slot `DAT_0479c3d0`. Both are linked into the same option list.

### 9.2 `rosHost` directly affects RAGE cloud URL host selection

The e161 XREF export decompiled several readers of `DAT_047b0050`, including:

- `FUN_02d8c014` at `0x02d8c014`: selects the parsed `rosHost` value when non-null/non-empty, otherwise uses the literal `roscaelifer.thevakhovske.eu.org`, then copies or combines that host into its output buffer.
- `CreateCompleteUrl` at `0x02da3e5c` and `CreateUrl` at `0x02da36d4`: both contain direct reads of the same `rosHost` value slot and the same default-host fallback.
- `rlInit` at `0x02d43ac4`: tests whether the parsed host is non-empty and whether override gate `DAT_047affd8` is clear; that condition selects helper `FUN_02d21dfc`, otherwise it selects `FUN_02d21f40`. The selected helper result is stored in `DAT_0479c3b8` and passed into subsequent initialization. The helper objects' exact semantic type is still unknown.

The e173 export independently confirms the same behavior using its own addresses: `rosHost` value slot `DAT_047e5450`; readers include `CreateCompleteUrl` (`0x02dc5bf0`), `CreateUrl` (`0x02dc5468`), `FUN_02da8324`, `FUN_02dace30`, and `rlInit` (`0x02d648e0`). The decompiled e173 readers also use the literal fallback `roscaelifer.thevakhovske.eu.org`. These e173 addresses were discovered from XREFs and are not inferred from the e161 address delta.

**Conclusion:** `-rosHost` is parsed by the native option system and demonstrably influences the hostname used by RAGE cloud URL construction in both e161 and e173. This closes the earlier question of whether the option is inert. It does not yet prove that every `GameTransactionBaseHttpTask` request uses this host, because `GetUrlHostName()` separately consults `rlRosServiceAccessTokenStore::GetAccessInfoForService(serviceIndex)` and validates service-scoped access info before copying a hostname.

### 9.3 `rlrosdomainenv` selector

The e161 value slot `DAT_0479c3d0` is read by `FUN_02d4b198` at `0x02d4b198`. It recognizes the exact strings `rage`, `dev`, `cert`, `prod`, `cert2`, and `ci-rage`, maps each to an internal constant, and caches the result. A null or unrecognized value leaves the default selector value. `rlInit` calls this function and maps the returned selector through a table into `DAT_0338c0cc`. The names strongly indicate environment selection, but the exact mapped host/environment semantics of those internal constants have not yet been decoded.

### 9.4 Next data-flow target

The next trace should follow the `rlInit` result global `DAT_0479c3b8` (and independently discovered e173 equivalent `DAT_047d17b8`) and the selector output `DAT_0338c0cc`, then identify any writer into `rlRosServiceAccessTokenStore`. Keep the cloud URL host path distinct from the transaction task's service-scoped Access Info hostname path until a direct data-flow edge connects them. The launcher-provided `GTAV_LAUNCH_TOKEN` consumer also remains unlocated.

## 10. Direct launcherV2 confirmation and GameTransactions Access Info (2026-12-16)

### 10.1 Source-version verification

Run #30's direct launcherV2 CleanSourceProject artifact 16983850293 contains the V2 engine pseudocode files:
- e161: native-reconstruction/launcherV2/assets/engine/e161.bin/functions-and-pseudocode.c
- e173: native-reconstruction/launcherV2/assets/engine/e173.bin/functions-and-pseudocode.c

The following ROS-related functions are present in these exact V2 pseudocode files, not only in the earlier legacy/reference export:
- e161: rlInit at 0x02d43ac4, custom-host helpers FUN_02d21dfc and FUN_02d21f40, GameTransactionBaseHttpTask::GetUrlHostName at 0x027b2dd8, and cloud/transaction consumers including FUN_02d7b314.
- e173: rlInit at 0x02d648e0, custom-host helpers FUN_02d42c18 and FUN_02d42d5c, and GameTransactionBaseHttpTask::GetUrlHostName at 0x027d0ef0.

The direct V2 e161 rlInit stores the selected helper result in DAT_0479c3b8, then passes it to FUN_02e7d008 while processing a fixed 0x3d2a-byte region; failure calls FUN_02e7ce7c. The V2 e173 equivalent stores the helper result in DAT_047d17b8, passes it to FUN_02e9f0c0 while processing the same 0x3d2a-byte region, and uses FUN_02e9ef34 on failure. The helper pairs use the same mutex/readiness/thread-interface/allocation pattern and distinguish the same object constants 0x10303 and 0x1010303. The exact helper-object type and the full semantics of the large initialization/read functions remain unknown.

Direct V2 pseudocode also shows DAT_047d17b8 being supplied to netHttpRequest::Init and used by numerous rage::rlCloud operations. This supports describing it as a cloud/network context handle created during rlInit, not as a proven access token or service hostname.

### 10.2 GameTransactions hostname lookup

The successful targeted XREF export run #14 (49838949576), artifact 17020011299, decompiled the transaction methods in both engine versions. The same methods and access-info pattern are independently present in Run #30's direct V2 pseudocode:

- GameTransactionBaseHttpTask::GetServiceName() returns GameTransactions.asmx.
- GetServerAppName() returns GamePlayServices.
- ContentType() returns Content-Type: application/text followed by CRLF.
- GetUrlHostName() uses the task's service index at this + 0x7c0 to select a service-scoped Access Info record. The selected record is accepted only when its stored service index matches, its state field equals 3, and two required character/validity fields are non-zero. It then copies the hostname field (at record offset +0x88) into the caller's buffer; otherwise it returns no host.
- The e161 method uses globals around DAT_047972f8 / DAT_047972fc; e173 uses its own globals around DAT_047cc6f8 / DAT_047cc6fc. Do not carry e161 global addresses into e173.
- NULLGameTransactionHttpTask is a separate fallback implementation that returns localhost as host and gametransactions/null as path.

This confirms that the normal GameTransactions task obtains its hostname from a service-indexed Access Info record, not by simply copying the rosHost option at the point of GetUrlHostName(). The record's writer/population path is still not identified. Although transaction setup also stores the rlInit context pointer in the task and invokes the host/path methods, no direct data-flow proof yet establishes that the custom -rosHost value populates the Access Info hostname field.

### 10.3 Current conclusion and next trace

Confirmed:
1. -rosHost is parsed and affects RAGE cloud URL construction in both e161 and e173.
2. rlInit creates a shared cloud/network context object, stores it in version-specific globals, and that context is used by rlCloud and transaction setup.
3. GameTransactions.asmx tasks independently request a valid hostname from a service-scoped Access Info record keyed by service index.

Still unknown:
- Which code writes the Access Info record fields and how service index/state 3 are established.
- Whether the Access Info hostname is derived from -rosHost, a separate environment/host configuration, or a ticket/service response.
- Where GTAV_LAUNCH_TOKEN is consumed and how it is associated with service access information / GSToken.
- The final complete service URL, HTTP verb enum mapping, TLS policy, and request/response schemas.

Next: trace all writers to the e161 Access Info record globals and independently discover the e173 equivalents from their own XREFs; follow the hostname and token fields back to the code that creates/updates the Access Info records. Keep this separate from the proven rlCloud host override and do not change Worker routes or implement guessed endpoints.


### 10.4 Provenance correction for ROS XREF run #16 (2026-12-17)

The `GhidraOptionXrefs` artifact `17034161234` from workflow run `49870205389` is **legacy/reference evidence**, not direct launcherV2 evidence. Its logs open `native_launcher_assets_engine_e161_bin` and `native_launcher_assets_engine_e173_bin`, and its output paths are under `launcher/assets/engine/`. Do not use this artifact to claim a V2 result. The V2 payloads have their own Ghidra projects named `native_launcherV2_assets_engine_*` and must be queried independently.

What the legacy XREF output does establish as a reference model:

- The service-indexed Access Info anchor is `DAT_047972f8` (e161) / `DAT_047cc6f8` (e173); the associated record starts at `DAT_047972fc` / `DAT_047cc6fc`, and the state fields are `DAT_04797ba4` / `DAT_047ccfa4`.
- `GetUrlHostName` copies the host string from the record base after checking service-index equality, state `3`, and validity fields. `ApplyServiceTokenHeader` reads the token string at record offset `+0x88` and prefixes it with `RSACCESS token=`. When the task's GSToken path is selected, it instead reads the session-manager token at offset `+0xc0` and prefixes `GSTOKEN token=`.
- XREF owners include `InitManager`, `FUN_027ae1c8` (e161) / `FUN_027cc2e0` (e173), and the larger transaction/session manager. The callback functions implement state transitions and allocate a 0x1f70-byte object, but the exported references do not yet identify the writer of the host/token strings.
- The current exporter queried the record base and state anchors but did not query the interior token field (`+0x88`). A V2 follow-up must independently discover the V2 globals, then query both the host field and token field, including `+0x88`; do not transplant these legacy addresses into V2.

No endpoint or Worker route change is justified by this evidence. Keep the `-rosHost` cloud-context path separate from the service-scoped GameTransactions Access Info store until a direct data-flow edge is proven.


## 11. V2 per-service Access Info response parser and positive field writers (2026-12-17)

Source: launcherV2-only cached Ghidra export, workflow Runs #18/#19 (50005968498 / 50005993968), artifact #18 17094550794 (Run #19 duplicate artifact 17093578751). These are direct V2 e173 pseudocode files under launcherV2/assets/engine/e173.bin/; do not mix addresses with e161. Both runs completed successfully, but they ran the older exporter commit 152c892 and therefore do not contain the later corrected dual-vtable export. Run #309 (50006368020, commit 2689da3) validates the updated exporter/tests only; it is not itself a new Ghidra extraction.

### 11.1 Positive writer: assignedServer and serviceAccessToken

The e173 per-service refresh-task vtable is anchored at 032c1f88 (FUN_02dae2c8 installs/uses this vtable for the refresh task). Its slot-15 response parser is exported as FUN_02da4bf8 in ros-access-info-vtable-functions.c (the raw vtable TSV records the slot pointer separately; preserve that distinction when comparing addresses).

The parser receives a parsed hierarchical response tree and a target Access Info record pointer through param_1 + 0xe00. For a Route node it searches assignedServer, then reads:
- assignedServer.port as an integer and writes it to record offset +0x84;
- assignedServer.id as an integer and writes it to record offset +0x80;
- assignedServer.url as a string and copies it to the start of the record (hostname/URL field);
- serviceAccessToken as a string and copies it to record offset +0x88.

It returns success only after both the record's first character (URL/host) and the character at +0x88 (service token) are non-zero. This is the first direct positive writer evidence for the e173 per-service Access Info hostname and service token. It supersedes the earlier statement that no positive writer had been found for e173.

The same parser also handles a Delay node. It reads Delay.reason and delaySeconds; recognized reason strings are NO_SERVER_AVAILABLE, GEO_MOVE, and NO_SERVERS_INGRESS. For GEO_MOVE, it writes the parsed delay seconds through the callback/state pointer at param_1 + 0xe08; the parser returns distinct small status values for the recognized delay cases. Do not infer the meaning of other status values beyond the pseudocode.

### 11.2 Response status/error fields and URL assembly

The same slot-15 parser examines top-level response metadata including Status, Error, Code, CodeEx, Context, Location, and Msg. Status == 1 takes a different callback path (virtual slot 0x98) from the non-success path (slot 0xa0, followed by an additional task-specific handler). This is evidence for the parser's response envelope, not a complete external API schema or proof that the wire format is JSON.

The per-service refresh task's slot-16 helper FUN_02d99c00 constructs a URL from its task host and path accessors, selecting https:// when the task's SSL-use virtual method returns true and http:// otherwise. This describes the URL formatter's branch; it does not establish the deployed endpoint's TLS policy.

### 11.3 Request/response boundary and remaining unknowns

The e173 refresh-task constructor FUN_02dae2c8 serializes a request field named ticket from the service-indexed buffer DAT_047ca4b8 + serviceIndex*0xf00. The response parser then writes assignedServer.url and serviceAccessToken into the service's Access Info record. This establishes a native per-service ticket-in / assigned-server-and-service-token-out exchange.

It still does not prove that the request ticket buffer is populated from Android's GTAV_LAUNCH_TOKEN; that requires tracing the positive writer of DAT_047ca4b8 back to the launcher environment consumer. It also does not yet establish the complete endpoint path, HTTP method enum mapping, exact wire serialization, or whether the custom GWSC Worker implements this exchange. Do not modify Worker routes or the production database based only on this static evidence.

The e161 artifact contains a separate parser at its own engine-specific addresses and must be traced independently before claiming parity. Keep all e161/e173 globals, task vtables, and function addresses separate.

### 11.4 Launcher credential environment consumer (e173)

The same e173 function FUN_02d6578c reads GTAV_LAUNCH_EMAIL and GTAV_LAUNCH_TOKEN once behind DAT_047e51d8. When both are present and non-empty, it allocates a 0xa58-byte native task object, installs vtable PTR_FUN_032bef50, copies the email into the object beginning at offset 0x6f0 (maximum 0x64 bytes plus terminator), and copies the launch token beginning at offset 0x755 (maximum 0x200 bytes plus terminator). It then queues the task through FUN_02d8fbc0 and unsets both environment variables. The e161 counterpart FUN_02d44970 shows the same environment-variable consumption pattern with its own globals and addresses.

This proves that the launch credential delivered by the Android launcher is consumed by a separate asynchronous native task. **SUPERSEDED BY §13:** the dedicated task callback now directly copies the launch token into a CreateTicketSc3 request and the serializer emits it as `launchToken`; the request separately includes the existing per-service `ticket` buffer. The positive writer of that per-service buffer remains unresolved, so the two token paths must still not be conflated.

### 11.5 Remaining unknowns and next action

The e161 artifact contains a separate response parser at its own engine-specific addresses; its field schema must be traced independently before claiming parity with e173. The complete endpoint path, HTTP method enum mapping, exact wire serialization, positive writer of the service-indexed refresh-ticket buffer, and whether the custom GWSC Worker implements this exchange remain unknown.

SUPERSEDED: corrected cached-project Runs #20–#22 completed and their manager/per-service/launch-credential vtable evidence is recorded in §12–§13. The current targeted response-helper export is Run #23 (`50095633921`); poll it and inspect its artifact before making backend changes.


## 12. Launcher credential task vtable identified (2026-12-17)

Source: corrected cached-project export Run #20 (`50008735335`), artifact `17095061704`, from `launcherV2/assets/engine/e161.bin` and `e173.bin`. This run successfully exports manager-level and per-service Access Info vtables for both engines.

The previously identified environment consumers install a third, distinct task vtable after object initialization:
- e161 `FUN_02d44970`: `PTR_FUN_0329cdf8`;
- e173 `FUN_02d6578c`: `PTR_FUN_032bef50`.

The earlier vtable pointers (`PTR_FUN_0329c2f0` / `PTR_FUN_032be448`) are assigned during base-object initialization, then replaced with the task-specific pointers above before email/token fields are copied and the object is queued. The `0xa58`-byte task therefore has a distinct callback table from both the manager Access Info response task and the per-service refresh task.

This closes the previous “unknown task vtable” gap and provides exact, independently recovered per-engine anchors. It does **not** yet prove that the task writes the per-service ticket buffers (`DAT_047950b8` in e161 / `DAT_047ca4b8` in e173), nor that its response populates the service Access Info records. The callback slots must be decompiled and traced for those data-flow edges. No GWSC Worker or Supabase changes are justified yet.

The exporter was extended in APKde commit `ba33f7a` to include this third role (`launch_credential_task`) with the per-engine addresses above. Run #21 (`50011216058`) completed successfully and produced artifact `17095812961`, containing all three vtables for e161 and e173. Its slot-24 helper is e161 `FUN_02d848a8` / e173 `FUN_02da56c4`; each constructs an `rlHttpTask` (size `0xe90`), copies a request-template buffer returned by virtual slot 12 into the task body area (`+0xe00`), records callback context at `+0xe80` / `+0xe88`, sets service index/version fields, derives host/URL through virtual accessors, configures the HTTP task, and enqueues it via the engine-specific dispatcher. This is a concrete HTTP-task construction path associated with the vtable, but it does NOT yet prove that the launch credential fields at `+0x6f0` / `+0x755` populate that request body or the per-service ticket buffers. Several executable vtable entries had no Ghidra Function at the initial export. APKde commit `972e08c` updates the exporter to create/decompile only missing launch-credential entries whose memory block is executable (data/RTTI pointers are left untouched). Run #22 (`50091835209`) completed successfully and artifact `17134696441` exposed the previously missing CreateTicketSc3 operation and serializer methods; see §13 for the credential data-flow evidence.

## 13. Native launcher credential → CreateTicketSc3 request (2026-12-17)

Source: APKde Run #22 (`50091835209`), artifact `17134696441` (`GhidraOptionXrefs`), cached Ghidra V2 projects for both e161 and e173. Exporter fix is commit `972e08c`; regression tests #311 (`50091790591`) passed.

### 13.1 Confirmed credential copy into the CreateTicketSc3 request task

Both engines' launch-credential task callback creates a 0x310-byte request task (`plVar14`) and copies the credential fields into the exact fields later serialized:
- email: launcher task offset `+0xde` is copied to request-task offset `+0xa8` (up to 100 bytes plus NUL);
- launch token: launcher task offset `+0x755` is copied to request-task offset `+0x10d` (up to 0x200 bytes plus NUL).

The request serializer then reads request-task `+0x10d` and emits it as RSON field `launchToken`; it reads request-task `+0xa8` and emits `email`. This closes the positive data-flow edge from `GTAV_LAUNCH_TOKEN` to the native request serializer.

### 13.2 Exact operation and request fields

The dedicated launch-credential task vtable slot 25 returns literal operation component `auth.asmx/CreateTicketSc3` in both engines: e161 `FUN_02dcce14`; e173 `FUN_02deeba8`.

The serializer is e161 `FUN_02d85a1c` / e173 `FUN_02da6838`. It serializes at least:
- `ticket`: current service-indexed ticket buffer (`DAT_047950b8 + serviceIndex*0xf00` in e161; `DAT_047ca4b8 + serviceIndex*0xf00` in e173), gated by the corresponding service-state array;
- `platformName`: literal `pcros`;
- `nickname`: empty string in the observed pseudocode;
- `launchToken`: copied native launcher token at request-task `+0x10d`;
- `fuzzyBuild`: build identity string when the loaded-module check allows it, otherwise empty;
- `email`: copied launcher email at request-task `+0xa8`.

The request uses the existing `rlHttpTask` configuration and dispatcher. Native launch token and existing per-service ticket are separate request fields; they are not interchangeable. The operation component is confirmed, but complete base URL, HTTP verb mapping, and exact on-wire encoding/headers remain open.

### 13.3 Response handling lead and remaining gap

The launch-task response handler (e161 FUN_02d84f64, e173 FUN_02da5d80) copies the task email at +0xde and a NUL-terminated string at +0x956 into engine-specific scratch storage (DAT_047b1308 / DAT_047e6708), validates the email, then calls helper FUN_02d801a8 / FUN_02da0fc4. Run #28 establishes that +0x956 is not raw HTTP response data: the nested CreateScAuthToken task sets its output destination to this field and slot 19 copies its parsed Result property there. The callback later reads this result from a service-indexed global string table alongside associated email/cache fields. The embedded CreateTicketSc3 response object at +0xb0 is a separate input to the ticket-buffer helper.

The response handler structure is closely mirrored across e161/e173, but helper addresses and globals are version-specific. Run #23 (`50095633921`) completed; helper bodies and positive base-buffer writes are documented in §14. Do not alter Worker/Supabase or claim the custom GWSC ticket is interchangeable with the native ROS ticket until the remaining response schema and service-index mapping are confirmed.

## 14. CreateTicketSc3 response helper writes the native ticket buffer (2026-12-17)

Source: APKde Run #23 (`50095633921`), artifact `17137365256` (`GhidraOptionXrefs`), exporter commit `e496e43`; cached V2 Ghidra projects for e161/e173.

### 14.1 Confirmed positive writes

The response helpers called by the CreateTicketSc3 response handlers are now decompiled:
- e161 `FUN_02d801a8(char *param_1)` at `0x02d801a8`;
- e173 `FUN_02da0fc4(char *param_1)` at `0x02da0fc4`.

In both helpers, after validating the supplied object and checking its state, the function copies the response-derived object into the native ticket-buffer base:
- e161: `memcpy(&DAT_047950b8, param_1, 0x42a)`;
- e173: `memcpy(&DAT_047ca4b8, param_1, 0x42a)`.

Both then copy metadata from `param_1 + 0x430` into `DAT_047954e8` / `DAT_047ca8e8`, and from `param_1 + 0x438` into `DAT_047954f0` / `DAT_047ca8f0`. They also update timing/cache fields and notify registered observers when relevant values change.

This proves that the CreateTicketSc3 response-processing path writes response-derived data into the native ticket-buffer base. It supersedes the previous statement that no positive write to the base buffer had been demonstrated.

### 14.2 Scope and remaining data-flow questions

The proven copy destination is the base buffer, not an expression explicitly indexed by `serviceIndex * 0xf00`. Other native serializers read per-service slots using `DAT_047950b8 + serviceIndex*0xf00` (e161) and `DAT_047ca4b8 + serviceIndex*0xf00` (e173). Do not claim that this helper writes every service slot or that the copied record is selected for arbitrary service indices.

The helper's `param_1` object contains the response-derived record, but this export does not identify every JSON/RSON response field that populated its offsets, nor prove the mapping from launcher email context to service index. Continue by tracing the response parser/object construction feeding this helper and the manager's service-index selection.

### 14.3 Updated status
- **CONFIRMED:** CreateTicketSc3 request carries `launchToken` separately from the existing `ticket` field (§13).
- **CONFIRMED:** response handler calls the helper above, and the helper copies 0x42a bytes into the native ticket-buffer base in both e161/e173.
- **NOT YET PROVEN:** complete response field schema, whether the base-buffer copy is propagated to nonzero service-index slots, full URL/path and HTTP verb mapping, and whether the current custom Worker implements this exchange.
- **PROVENANCE:** Run #23 `50095633921`, artifact `17137365256`, `ros-host-result-functions.c` for e161/e173, helper bodies at lines 396–732. The same artifact shows per-service serializers reading service-indexed buffers.

No Worker, Supabase, V-Clean client, or APK changes were made. Static Ghidra evidence only; no live ROS exchange or Online runtime test is claimed.


### 14.4 Response callback source object

Run #23 also exported launch-credential task vtable slot 4, the callback that processes CreateTicketSc3 task completion: e161 FUN_02d84f64 and e173 FUN_02da5d80. Both callbacks copy the task email from +0xde and the string at +0x956 into separate scratch buffers. Run #28 identifies the +0x956 string as the extracted Result property from the nested CreateScAuthToken task, not raw response text. The callbacks then call the corresponding helper with plVar2, initialized as param_1 + 0x16 (task byte offset +0xb0): e161 FUN_02d801a8(plVar2) and e173 FUN_02da0fc4(plVar2). The helper memcpy(..., param_1, 0x42a) therefore copies the distinct embedded CreateTicketSc3 response object beginning at +0xb0 into the native ticket-buffer base.

This establishes the immediate source address of the copied response-derived object. It does not identify the individual wire response field names or prove how the HTTP/RSON parser maps them into the embedded object. The next target is the parser/deserializer path for the task's response object at `+0xb0`, then service-index propagation.


### 14.5 Run #24 request-helper classification

Run #24 (`50105229838`), artifact `17140493030`, exporter commit `7629fb7`, completed successfully and exported both request helpers. Direct inspection shows:
- e161 `FUN_02d795c4` is an HTTP request-configuration helper. It resets/configures the request object, applies a selected method through `FUN_02cfbdb0`, appends optional request data, conditionally sets `Content-Type: application/x-www-form-urlencoded; charset=utf-8`, and stores callback/context metadata.
- e173 `FUN_02da8324` is ROS host/URL selection and configuration. It checks supplied URL text against the Rockstar ROS hostname and configured `rosHost` (`DAT_047e5450`, fallback `roscaelifer.thevakhovske.eu.org`), then calls `FUN_02da7eb4` to construct URL-related state from the current Access Info base record when `param_2 == 0`.

Both helpers are request plumbing, not response deserializers, and their observed responsibilities are not identical. The nested CreateScAuthToken task's output destination is parent +0x956, capacity 0x100; Run #28 shows its slot-19 handler copies the parsed Result string there. The separate embedded CreateTicketSc3 response object copied by the completion helper begins at +0xb0. Keep these as distinct data paths.


### 14.6 Nested HTTP task and deserialization target (Run #23 artifact reinspection; exporter follow-up)

Re-reading both slot-4 callback bodies in Run #23 artifact `17137365256` shows that the launch-credential task constructs a subordinate `rlHttpTask` during its request-setup state. In both engines it allocates `0xe10` bytes, initializes the HTTP task, and installs a primary task vtable plus a secondary HTTP-base vtable:
- e161 primary `PTR_FUN_0329d2d8`, secondary at subobject `+0x7c0` `PTR_FUN_0329d0b0`;
- e173 primary `PTR_FUN_032bf430`, secondary at subobject `+0x7c0` `PTR_FUN_032bf208`.

The callback configures the URL through the secondary object's virtual URL/host accessors, stores the per-engine helper-result context at child task +0x738, configures the request using FUN_02d795c4 (e161) / FUN_02da8324 (e173), adds request fields ticket, audience=Game, ttlminutes formatted from literal 0xa8c0 (43,200 minutes), and empty userdata, then points the child task's output buffer (child +0xe00, capacity 0x100) at parent task +0x956 before queueing it through the engine's HTTP dispatcher (FUN_02d6eda4 e161 / FUN_02d8fbc0 e173). Run #28 identifies the value written there as the parsed Result property, not the raw response body. The precise conditional source selected for ticket is controlled by parent task state; do not infer it is the launcher token.

This confirms a subordinate HTTP request and extraction of its Result property into the parent string field +0x956; it does not reveal the generic framework path that populates the parent's separate embedded object at +0xb0. That object is consumed after CreateTicketSc3 completion by FUN_02d801a8 / FUN_02da0fc4; its individual wire-field mapping remains unknown.

**Exporter follow-up:** commit `7fd619c` added the two subordinate HTTP-task vtables; Tests #314 (`50132330321`) passed. Run #25 (`50132666536`) completed/success at commit `8602437`; its vtable findings are recorded in §14.7. The current follow-up exporter adds the engine-specific HTTP dispatchers `FUN_02d6eda4` (e161) / `FUN_02d8fbc0` (e173) to the pseudocode output so the generic task completion/callback path can be traced.

No Worker, Supabase, V-Clean client, or APK changes were made. Evidence is static Ghidra pseudocode only; no live ROS exchange or Online runtime test is claimed.


### 14.7 Subordinate HTTP-task vtable result (Run #25)

Run #25 (`50132666536`) completed successfully on APKde `main` at exporter commit `8602437`; artifact `GhidraOptionXrefs` id `17154225320` contains both e161/e173 subordinate task tables and pseudocode.

- **CONFIRMED (static, both engines):** primary task vtables are e161 `0329d2d8` and e173 `032bf430`; their exported slot 29 (`FUN_02dd152c` / `FUN_02df32c0`) is task teardown/destruction, not response parsing.
- **CONFIRMED (static, both engines):** the secondary HTTP-base vtable slot 12 is e161 `FUN_02d8bb80` and e173 `FUN_02dac99c`. Each receives a `netHttpRequest`, reads the numeric status from request `+0x500` (falling back to parsing `GetStatusCodeString` when negative), applies HTTP status/redirect/cache validation policy, and returns an accept/reject result. This is HTTP response validation, not body deserialization or population of parent task `+0xb0`.
- **CONFIRMED (static, both engines):** the secondary-base host-filter method is e161 `FUN_02d8bf4c` / e173 `FUN_02dacd68`; it obtains URL text through a virtual accessor and wildcard-compares it against configured host patterns. It is host policy, not a response parser.
- LIMIT / CONCLUSION (superseded by Run #28): +0x956 stores the nested CreateScAuthToken task's extracted Result string, not the raw HTTP body and not data converted into +0xb0. The embedded object at +0xb0 is a separate CreateTicketSc3 response path whose generic parser remains unknown. Primary slot 29 is teardown; the inspected secondary slots are HTTP status and host-policy helpers. Keep these paths and engine-specific addresses separate; evidence is static Ghidra pseudocode only.

No Worker, Supabase, V-Clean client, or APK changes were made. No live ROS exchange or Online runtime success is claimed.


### 14.8 Generic HTTP dispatcher export follow-up

Run #25's primary/secondary task vtables exposed HTTP status and host-policy methods but not the generic parser for the embedded CreateTicketSc3 object. The callback reads the nested CreateScAuthToken Result string from parent +0x956, then independently invokes the response-copy helper with the embedded CreateTicketSc3 object pointer (param_1 + 0xb0). These are separate outputs consumed in the same callback, not a raw-body-to-object conversion; the producer/deserializer for +0xb0 remains unidentified.

To trace the missing generic framework layer, exporter commit `c3347e2` adds direct decompilation of the independently recovered dispatcher entry points e161 `FUN_02d6eda4` and e173 `FUN_02d8fbc0`. Tests Run #315 (`50135777886`) was triggered by the commit and was in progress at dispatch time. Cached-project export Run #26 (`50135826257`) was dispatched on `main` with source cache run `49700042302`; inspect its dispatcher pseudocode after completion. No runtime or backend changes are authorized by this static-analysis step.


### 14.9 Run #26 dispatcher result

Run #26 (`50135826257`) completed/success; artifact `17155681965`. Tests #315 (`50135777886`) passed. Both exported dispatcher bodies (e161 `FUN_02d6eda4`, e173 `FUN_02d8fbc0`) validate task state, check existing entries and insert into task-ID, status and queue-ID maps. They return success/failure; neither body reads HTTP response data or populates parent `+0xb0`. This is enqueue/registration, not completion. Next locate consumers of the registered task and its virtual update/completion dispatch, rather than treating enqueue as the parser. Static evidence only; no backend or client changes.

### 14.10 Task completion export follow-up

Run #26 artifact search confirms dispatcher call sites are widespread; the dispatcher inserts into task ID/status/queue maps. `m_MapNodeByTaskId` appears only in the dispatcher bodies in the exported artifact, not in a consumer. This is a limitation of the export, not evidence that consumers do not exist. Exporter commit `08e59839` adds symbol-name hints for task/HTTP update, completion and processing candidates. Run #27 (`50140941984`) completed/success, artifact `17156281988`; Tests #316 passed. Search of all 22 exported files found no TaskUpdate, TaskComplete or TaskProcess names. Symbol hints did not identify the missing completion path. Next trace concrete vtable targets and registered-task consumers rather than relying on names. No runtime or backend changes.


### 14.11 Nested CreateScAuthToken response extraction (Run #28)

Run #28 (50143337385) completed successfully on APKde main at exporter commit 03fd770; artifact GhidraOptionXrefs id 17159116136 contains the recovered nested-task vtables and pseudocode for both exact V2 payloads. Regression Tests Run #317 (50143328465) also passed on the same commit.

- CONFIRMED (both engines, endpoint component): primary create_ticket_http_task vtable slot 18 returns auth.asmx/CreateScAuthToken when the engine selector is 1, otherwise socialclub.asmx/CreateScAuthToken (e161 FUN_02d9371c; e173 FUN_02db4538). Slot 26 returns launcherservices when task +0xdf4 is 1, otherwise gameservices (e161 FUN_02d8bfe4; e173 FUN_02dace00). These are path components only; this export does not establish the complete URL or HTTP verb.
- CONFIRMED (request/output wiring): the launch-credential callback allocates a nested 0xe10-byte rlHttpTask, adds ticket (conditional parent-state source), audience=Game, ttlminutes=43200 (literal 0xa8c0), and empty userdata. It sets child +0xe00 to parent +0x956 and child +0xe08 to 0x100, then enqueues the child. Do not equate this conditional ticket with the separately serialized launchToken.
- CONFIRMED (response-property handler): primary task vtable slot 19 is e161 FUN_02d93740 and e173 FUN_02db455c. Each walks the linked response-property nodes beginning at param_3+0x30, searches the exact key Result, requires node status zero and a non-null value pointer, checks strlen(value) is less than the output capacity, copies the NUL-terminated value to the configured output pointer, sets the out-status to zero, and returns success. Missing, invalid, or oversized values take the failure path (out-status -1).
- CORRECTION: parent +0x956 is therefore the destination for the extracted Result string from the subordinate CreateScAuthToken response, not raw HTTP response bytes. The launch callback later copies it into DAT_047b1308 (e161) / DAT_047e6708 (e173); a separate native function indexes these arrays by service index and compares the string alongside associated email/cache fields. The token's higher-level semantic role is not yet proven.
- STILL UNKNOWN: the generic parser/deserializer that populates the launch-credential task's separate embedded CreateTicketSc3 response object at +0xb0, individual wire fields mapped into that object, propagation from the base ticket buffer to arbitrary service-indexed slots, complete URL/path, and HTTP verb mapping. Do not merge the child Result-string path with the +0xb0 response-object path.

No Worker, Supabase, V-Clean client, or APK implementation was changed. This is static Ghidra evidence for e161/e173 only; no live ROS exchange or Online runtime success is claimed. The next investigation should target the producer/deserializer of the separate +0xb0 CreateTicketSc3 object and service-index propagation, not treat +0x956 as a raw-body buffer.


### 14.12 Generic HTTP response dispatch and CreateTicketSc3 request envelope (Run #28)

Run #28's shared vtable slot 15 implementation confirms the generic response path used by the nested HTTP task. The same function is present as e161 FUN_02d83ddc / e173 FUN_02da4bf8 in the manager, per-service refresh, and create-ticket HTTP-task vtables.

- **CONFIRMED (response accumulation and structured parse):** slot 15 appends the callback's response text (`param_2`, including its NUL terminator) to the task's datGrowBuffer at `param_1[0x1d1]`. It then parses a memory-backed representation using the `memory:$%p,%d,%d:%s` source passed to e161 FUN_028d8d30 / e173 FUN_028f6e6c. It reads top-level `Status`, locates `Error`, and extracts `Code`, `CodeEx`, `Context`, `Location`, and `Msg` from the resulting property tree. The parser/tree format is evidenced by the property traversal; do not label it JSON without separate proof.
- **CONFIRMED (success/failure callback split):** when parsed `Status == 1`, slot 15 dispatches through task vtable offset `+0x98` (slot 19); otherwise it dispatches through `+0xa0` (slot 20) and records the error path. For the nested CreateScAuthToken task these are e161 `FUN_02d93740` / `FUN_02d8c1bc` and e173 `FUN_02db455c` / `FUN_02dacfd8`. Slot 19 extracts `Result` to the configured child output pointer; slot 20 writes failure status `-1`. This links the generic structured response parser to the previously established parent `+0x956` Result string.
- **CONFIRMED (outer CreateTicketSc3 endpoint and outbound form):** launch-credential task vtable slot 25 returns the literal `auth.asmx/CreateTicketSc3` in both e161/e173 (e161 `FUN_02dcce14`; e173 `FUN_02deeba8`). Slot 26 serializes `ticket`, `platformName=pcros`, `nickname` (empty), `launchToken` (task `+0x10d`), `fuzzyBuild` (conditional on the module check), and `email` (task `+0xa8`). Its `ticket` value is selected from the service-indexed native ticket buffer when the corresponding flag is set, otherwise the empty string. This proves request-field mapping and that `ticket` is distinct from `launchToken`; it does not prove response-field mapping.
- **STILL UNKNOWN:** the producer/deserializer and wire-field mapping for the outer CreateTicketSc3 response object copied from task `+0xb0`, plus propagation from the base ticket buffer into arbitrary service-indexed slots. The generic parser above is proven for the nested child HTTP-task response, not yet for the outer embedded object. Keep the two task classes and response paths separate.

Evidence is static Ghidra pseudocode from artifact 17159116136 for e161/e173; no live ROS exchange or Online runtime success is claimed.


### 14.13 Outer CreateTicketSc3 HTTP task primary vtable target (next export)

Run #28 exposed the exact outer HTTP-task constructor path in launch-credential task slot 24: e161 FUN_02d848a8 / e173 FUN_02da56c4 allocates a 0xe90-byte rlHttpTask, assigns a primary vtable at object base and the already-exported HTTP-base secondary vtable at +0x7c0, stores its two trailing callback/context arguments at +0xe80/+0xe88, builds the URL/request, invokes the parent task's slot-26 form serializer, then enqueues it through the HTTP dispatcher.

- **CONFIRMED (outer HTTP-task primary vptr):** e161 constructor writes primary vptr `PTR_FUN_0329cd10`; e173 writes `PTR_FUN_032bee68`. The secondary HTTP-base vptr remains e161 `0329d0b0` / e173 `032bf208`. This primary table is distinct from the nested CreateScAuthToken task's `0329d2d8` / `032bf430` table.
- **CONFIRMED (one generic request-builder call site):** e161 calls `FUN_02d848a8` with `&DAT_047957c0` and `&DAT_04795e00`; e173 calls `FUN_02da56c4` with `&DAT_047cabc0` and `&DAT_047cb200`. The helper stores these as the outer HTTP task's `+0xe80/+0xe88` fields. Their semantic role is not assigned yet; do not label them response buffers or callbacks until the primary vtable confirms it.
- **TOOLING CHANGE:** APKde commit `0042d8f` adds a separate `launch_credential_http_request_task` vtable export role for e161 `0329cd10` and e173 `032bee68`, and enables executable-only recovery for its slots. The next Ghidra export should reveal whether its slot 19/20 handlers deserialize the outer CreateTicketSc3 object at `+0xb0` or delegate elsewhere.

Do not confuse this outer primary table with the nested CreateScAuthToken primary vtable or the shared HTTP-base secondary table. No native implementation changes.


### 14.14 Outer CreateTicketSc3 response handler (Run #29)

Run #29 (`50148170617`) succeeded; artifact `17160675883` (336.3 KB), exporter commit `4460879`. The outer primary vtable is resolved in both engines:

- e161 `launch_credential_http_request_task` primary vptr `0329cd10`: slot 18 `FUN_02d83d2c`, slot 19 `FUN_02d846e4`, slot 20 `FUN_02d8c1bc`.
- e173 primary vptr `032bee68`: slot 18 `FUN_02da4b48`, slot 19 `FUN_02da5500`, slot 20 `FUN_02dacfd8`.
- **Slot 18 is the raw response-buffer accessor:** both implementations return `task + 0xe00`.
- **Slot 19 is the outer response success handler:** if response argument `param_3` is non-null, it initializes a temporary parser/context object (20,216 bytes on stack), parses `param_3` into that object, then passes the parsed object plus `*(task + 0xe80)` to a second helper. It returns success only when both helper stages report success. e161 helper chain: `FUN_02d81088` -> `FUN_02d81b00(param_3, state)` -> `FUN_02d815d0(state, *(task+0xe80))`; e173: `FUN_02da1ea4` -> `FUN_02da291c(param_3, state)` -> `FUN_02da23ec(state, *(task+0xe80))`.
- **Slot 20 is the outer failure handler:** sets the supplied status word to `-1` in both builds.


### 14.15 Outer CreateTicketSc3 response schema (Run #30)

Run #30 (`50221621311`) succeeded on APKde commit `5f6d27b`; artifact `GhidraOptionXrefs` id `17194001251` (350.2 KB). The exported pseudocode is in `launcherV2/assets/engine/e161.bin/ros-host-result-functions.c` and the corresponding e173 file. The three response helpers were successfully decompiled in both builds. This resolves a substantial part of the outer response contract:

- **CONFIRMED (response envelope):** the middle helper (`FUN_02d81b00` e161 / `FUN_02da291c` e173) searches the parsed property tree for `Result`, then reads ticket data from that result node. It strips any namespace prefix before comparing node names. This is distinct from the nested `CreateScAuthToken` response parser.
- **CONFIRMED (required scalar fields):** `Ticket` must exist, be a value node, and contain a non-null string; it is copied to the response-state ticket buffer at `+0x4cf5` (up to 0x1ff bytes). `SecsUntilExpiration` must exist as a value node and parse as an integer into state `+0x430`. `PlayerAccountId` must exist as a value node and parse as an integer at state base. `SessionKey` must exist as a value node with a non-null string; the parser copies up to 0x30 bytes into state `+0x4c48` and terminates it.
- **CONFIRMED (additional response fields consumed):** `Region` (integer), `Privileges` (string), `SslServices` (list of strings, capped at 32 entries), `DisabledSecurityFlags` (integer), `SessionId` (64-bit integer), `SessionTicket` (string), `CloudKey` (string), `PublicIp` (parsed IP string), `PosixTime` (unsigned 64-bit integer), and `IsSubAccount` (typed helper read) are read by this response path. Some are optional in the visible control flow; do not assume every one is mandatory.
- **CONFIRMED (additional delegated parsing, Run #31):** helper calls e161 `FUN_02d82924`, `FUN_02d82f48`, and `FUN_02d83504`; e173 `FUN_02da3740`, `FUN_02da3d64`, and `FUN_02da4320` parse `Privs`, `Services`, and `RockstarAccount` respectively. `Privs` and `Services` are permissive/optional at this layer; `RockstarAccount`, when present, requires a valid `RockstarId`. Exact behavior is recorded in §14.16.
- **CONFIRMED (consumer handoff and constructor arguments):** final helper `FUN_02d815d0` / `FUN_02da23ec` receives the parsed state and the pointer from outer task `+0xe80`; it validates/transforms response data and writes the resulting state through that pointer. The launch-credential task slot24 stores its `param_4`/`param_5` arguments verbatim at `+0xe80/+0xe88`; `param_4` must be non-null. The observed call site passes e161 `&DAT_047957c0` and `&DAT_04795e00`, and e173 `&DAT_047cabc0` and `&DAT_047cb200`. The `+0xe80` targets are initialized as persistent globals during startup and also enter their engine's state-update path (`FUN_02d801a8(&DAT_047957c0)` e161; `FUN_02da0fc4(&DAT_047cabc0)` e173). This strongly grounds `+0xe80` as the persistent launch/credential response-state object that receives the parsed ticket data. `+0xe88` is stored but no read/use was identified in the exported constructor/slot18–20 response path; its semantic role remains unknown.
- **UNKNOWN:** exact JSON/XML serialization format at the HTTP boundary, whether all tree nodes are direct children or may be nested, business semantics of the service host/endpoint pairs and privilege identifiers, and the meaning of `+0xe88` (`DAT_04795e00` / `DAT_047cb200`). The decompiler exposes a property-tree representation; this evidence does not prove the original wire encoding.

The e161 and e173 exports show the same field-name set and required-field behavior in the corresponding parser. Do not modify Worker/Supabase or native/client code based on assumptions beyond this confirmed mapping. APKde commit `5522833` adds the six delegated parser helpers; push Tests #322 (`50223883528`) and manual Tests #323 (`50225375453`) both passed. Ghidra Run #31 (`50225524080`) succeeded and published artifact `17195920548` (358.4 KB). Static reverse engineering only; no live server response or online success is claimed.
- This definitively separates outer CreateTicketSc3 response processing from nested CreateScAuthToken Result-string extraction. Slot24 forwards `param_4`/`param_5` unchanged into the outer task; current xrefs establish the persistent response-state globals for `+0xe80`, while `+0xe88` remains opaque.

**Next analysis target:** trace whether `+0xe88` participates in another completion/lifetime path and identify the consumer that uses the service host/endpoint entries. Do not yet claim exact HTTP wire encoding or service-index mapping.

Static Ghidra pseudocode from e161/e173 only; no live ROS response or Online success is claimed.


### 14.16 Nested CreateTicketSc3 fields — Run #31

Run #31 (`50225524080`) completed successfully on APKde main commit `7d6a62b`; artifact `GhidraOptionXrefs` id `17195920548` (358.4 KB). The added helper pseudocode is in `launcherV2/assets/engine/e161.bin/ros-host-result-functions.c` and the corresponding e173 file. All six helpers decompiled successfully in both builds, with matching structure and field names.

- **CONFIRMED — `Privs` collection:** e161 `FUN_02d82924` / e173 `FUN_02da3740` reads a `Privs` child under `Result` into a fixed table of 28 slots, each 16 bytes. Each processed row uses integer `id` (only ids below 28 are accepted), a `g` value interpreted as integer 0/1 or textual `true`/`false`, and optional `ed` parsed as unsigned 64-bit. The native code sets validity/grant bits and records `ed` when valid. The collection is optional to the outer response parser: missing `Privs` leaves the table cleared and does not fail the `Result` parse. The native meaning of each privilege id and the semantic meaning/unit of `ed` are not established by this helper alone.
- **CONFIRMED — `Services` collection:** e161 `FUN_02d82f48` / e173 `FUN_02da3d64` reads a `Services` child. If present, it expects an integer `Count`; each iterated service record supplies string fields `ep` and `h`. The parser copies `ep` into a per-record buffer (up to 255 bytes) and `h` into the corresponding host buffer (up to 63 bytes), with 0x140-byte record stride and a maximum of 32 entries. It also contains a `Hosts`-collection traversal variant. If `Services` is absent, the output count remains zero; the helper itself does not fail the overall response parse.
- **CONFIRMED — `Services` host-routing consumers:** e161 outer `launch_credential_http_request_task` slot 13 `FUN_02d84758` and e173 slot 13 `FUN_02da5574` both obtain a candidate string through virtual slot `+0x70`, wildcard-compare it against each Services record's `ep` buffer at record offset `+0x40`, and on match copy the record's `h` value at record offset `+0` into the URL-host output. If no record matches, both fall back to the configured `-rosHost` value or built-in default host. The same routing algorithm is also present in e161 manager-access-info task slot 13 `FUN_02d8c014` / e173 `FUN_02dace30`. Thus, `ep` is a match pattern and `h` is the selected host; importantly, this lookup is directly used by the outer CreateTicketSc3 HTTP task itself. The table is therefore a routing-rule list, not a direct numeric service-index map; how other transaction tasks are assigned indices remains separate/unknown.
- **CONFIRMED — `RockstarAccount` object:** e161 `FUN_02d83504` / e173 `FUN_02da4320` reads a `RockstarAccount` child. The entire object is optional: if absent, the helper returns success. If present, `RockstarId` is mandatory, must be a value node, and must parse as a signed 64-bit integer; missing/invalid `RockstarId` makes this helper fail and therefore causes the outer response parser to fail. Additional optional fields consumed are `Age` (integer), `AvatarUrl` (string), `CountryCode` (string), `Email` (string), `LanguageCode` (string), `Nickname` (string), and `ZipCode` (string). These fields are copied into the native account sub-structure; field-specific buffer limits are enforced by the native code.
- **CONFIRMED — parser parity:** e161 and e173 contain the same `Privs`, `Services`, and `RockstarAccount` key names and the same required-vs-optional behavior. This supports a shared logical response model across both engine versions, while not proving the original HTTP serialization format.
- **UNKNOWN — wire representation:** the helpers operate on the native parsed property tree. They do not establish whether the server must send JSON, XML, or another serialization, nor exact namespace/casing rules for every node. Some comparisons are case-sensitive while individual property lookups may be case-insensitive; do not generalize casing behavior beyond the decompiled operation.



### 14.17 Outer CreateTicketSc3 task lifecycle and `+0xe88` (Run #31 follow-up)

A focused follow-up of the outer task's inherited lifecycle slots in artifact `17195920548` established:

- **CONFIRMED — shared lifecycle entries:** outer `launch_credential_http_request_task` slots 29/30 reuse e161 `FUN_02dcce20` / `FUN_02dcce4c` and e173 `FUN_02deebb4` / `FUN_02deebe0`, which are also launch-credential task slots 0/1. They perform vptr/base-task teardown and allocator cleanup. Outer slots 32/33 reuse e161 `FUN_02d84f44` / `FUN_02d84f64` and e173 `FUN_02da5d60` / `FUN_02da5d80`, also launch-credential task slots 3/4; these implement state/update control. The longer slot-33 routine also builds/queues the distinct nested `CreateScAuthToken` HTTP task. These exported implementations contain no read of the outer task's `+0xe88` field.
- **CONFIRMED — `+0xe88` is the HTTP response `datGrowBuffer*` (correction to the earlier read-search result):** the constructor's second argument is stored verbatim at task `+0xe88`. In e161, `param_4=&DAT_047957c0` and `param_5=&DAT_04795e00`; in e173, `param_4=&DAT_047cabc0` and `param_5=&DAT_047cb200`. In both builds, `param_5` is exactly `param_4 + 0x640`. The decisive reader is shared HTTP vtable slot 15: e161 `FUN_02d83ddc`, e173 `FUN_02da4bf8`. Ghidra renders its access as `this = (datGrowBuffer *)param_1[0x1d1]`; `0x1d1 * 8 == 0xe88`, so this is a direct read of task `+0xe88`. The method calls `rage::datGrowBuffer::Preallocate`, reads the buffer's size/capacity/flags at offsets `+0x8/+0xc/+0x10`, and `memcpy`s incoming response text (`param_2`) into the grow buffer. It then parses the supplied response text as a memory-backed property tree, reads `Status` and `Error` (`Code`, `CodeEx`, `Context`, `Location`, `Msg`), and dispatches success/failure through task virtual slots `+0x98/+0xa0`. Therefore `+0xe88` is the response-body accumulation buffer pointer, not an unidentified callback argument. The earlier statement that no read existed was incorrect because Ghidra expressed the access as array element `param_1[0x1d1]`, not literal `+0xe88`.
- **CONFIRMED — adjacent observer-list structure in the same backing object:** at offset `+0x48` from the pointer target is an intrusive-list head (`DAT_04795e48` e161 / `DAT_047cb248` e173), followed by tail/count fields at `+0x50/+0x58`. Startup code registers callback-bearing nodes into this list (e161 `DAT_047972c8` and `DAT_047b0330`; e173 `DAT_047cc6c8` and `DAT_047e5730`). Access Info manager update code traverses the list and invokes each entry's function pointer at node `+8` (e161 `ros-access-info-functions.c` around 1272–1309; e173 corresponding region around 1272–1309). This is adjacent state in the same +0x640 backing object; it should not be confused with the direct `datGrowBuffer*` use of task `+0xe88`.
- **CORRECTION — why the earlier search missed the reader:** searching only for the literal text `+0xe88` misses Ghidra's array-index rendering. In slot 15, `param_1[0x1d1]` is the exact same offset and is the direct `datGrowBuffer*` read described above. The separate inherited lifecycle slots 29/30/32/33 still do not read this field in their exported pseudocode.
- **CONFIRMED — Services match input composition:** outer slot13 host resolver (e161 `FUN_02d84758`, e173 `FUN_02da5574`) calls virtual slot `+0x70`; the corresponding slot14 builder (e161 `FUN_02d83d34`, e173 `FUN_02da4b50`) formats a candidate using `"%s/%d/%s/%s"` from a config base, integer at base `+0x10`, and two virtual components. The outer task's slot26 (`FUN_02d8bfe4` / `FUN_02dace00`) returns `launcherservices` when task field `+0xdf4 == 1`, otherwise `gameservices`. The generated candidate is then wildcard-matched against `Services.ep`; the other component values and the full runtime candidate are not yet established. This narrows the role of `ep` to matching the host resolver's generated service-path/request identity, without claiming a numeric service-index mapping.

**Next target:** determine whether the `datGrowBuffer` retained at `+0xe88` is only an accumulator/logging mirror or is also consumed later by completion code, and map generated `Services.ep` identities to transaction service indices. The direct response-buffer role is now confirmed; exact buffer lifetime/ownership and any further readers remain to be traced. Static Ghidra evidence only; no backend/client/runtime changes and no live Online claim.
These findings refine the `Result` contract and prove one manager Access Info host-routing path, but do not establish the full server API or numeric service-index mapping. No live ROS response was captured and no Online success is claimed. Do not change Worker/Supabase/client/native implementation based only on this static mapping.


### 14.18 Access Info observer callback bodies (Run #32)

Run #32 (`50229587880`) completed successfully on APKde `main` commit `14533fc`; artifact `GhidraOptionXrefs` id `17197300960` (390.4 KB). The added callback bodies are in `launcherV2/assets/engine/e161.bin/ros-host-result-functions.c` and the corresponding e173 file. The export logs report successful decompilation for e161 `FUN_02d8d89c`, `FUN_02dbc374`, and e173 `FUN_02dde108`.

- **CONFIRMED — the observer dispatcher supports two callback call shapes:** e161 `FUN_027ae1c8` / e173 `FUN_027cc2e0` walk the intrusive list. For a node whose first word is zero, the function pointer at node `+8` is called with one argument, `&local_c0`. For the tagged/indirect callback form, it resolves the callback target and calls it with two arguments `(plVar39, &local_c0)`. Node traversal uses the link at `+0x10`. Therefore it is incorrect to describe every callback as receiving the same one-argument interface.
- **CONFIRMED — e161 two-argument callback `FUN_02d8d89c`:** its signature is `void FUN_02d8d89c(long param_1, undefined8 *param_2)`. It queries a virtual state from `param_2`, checks additional status/context fields at `param_2+8` and `param_1+0x30`, then branches on `DAT_04795338`. When that global is zero, it can invoke `FUN_02d4e01c`, move a context state from 1 to 4 with result `-1`, clear a byte at `param_1+0xbc`, and set a delay/value at `param_1+0x8d8` to 86,400,000. When the global is nonzero and the context state at `param_1+0x8dc` is not 1, it invokes `FUN_02d8d4ac`. This callback therefore participates in Access Info request/state control; do not reinterpret it as the CreateTicketSc3 response parser.
- **CONFIRMED — `FUN_02d8d4ac` is the e161 per-service refresh-task constructor:** its separately exported body creates a `0xe10`-byte `rlHttpTask`, uses per-service state, writes the service index into task `+0xdf0`, chooses the ticket from `DAT_047950b8 + serviceIndex*0xf00` (or an empty string for the non-valid case), configures callback/state pointers at `+0xe00/+0xe08`, and enqueues through `FUN_02d6eda4`. `FUN_02d8d89c` calls this helper in one gated branch, but the decompiler does not show an explicit call argument there; the exact service index/context supplied on that callback path remains UNKNOWN.
- **CONFIRMED — one-argument cache-clear callbacks:** e161 `FUN_02dbc374` and e173 `FUN_02dde108` query a virtual state from their argument. When it returns zero, they lock their engine-specific mutex and clear an indexed memory region with `memset`: e161 uses `DAT_047aff08` / `DAT_047aff10` / `DAT_047b0098`; e173 uses `DAT_047e5308` / `DAT_047e5310` / `DAT_047e5498`. The offset is selected by the integer at argument `+8`, and the clear length comes from the corresponding 16-bit length table. The semantic identity of these cleared caches is not proven; they are not shown reading the outer response `datGrowBuffer`.
- **UNKNOWN — e173 counterpart:** Run #32 did not export a two-argument e173 counterpart to e161 `FUN_02d8d89c`. Do not assume e161/e173 callback parity for this role. e173 `FUN_02dde108` is the one-argument cache-clear callback that parallels e161 `FUN_02dbc374`.
- **RESPONSE-BUFFER LIMIT:** none of these three exported callback bodies directly reads the outer task `+0xe88` `datGrowBuffer*`. This narrows the callback path but does not prove that no other completion/lifetime code reads the buffer; its complete XREF and ownership path remain open.

**Next:** identify the e173 equivalent (if any) of the e161 two-argument state callback; determine what `param_1` represents and which service index reaches `FUN_02d8d4ac`; continue tracing all readers/owner of the outer `+0xe88` response buffer; map generated `Services.ep` match identities to transaction service indices/task selection. This is static Ghidra evidence only. It does not establish wire encoding, the full ROS API contract, or live Online success, and does not justify Worker/Supabase/client/native-runtime changes.


### 14.19 Services.ep candidate identity — manager operation recovered (Run #33)

Run #32 artifact `17197300960` established the shared slot-14 builder; Run #33 artifact `17199157148` resolves the manager Access Info slot18 component in both engines.

- **CONFIRMED — candidate builder:** e161 `FUN_02d83d34` / e173 `FUN_02da4b50` formats `"%s/%d/%s/%s"` from a copied `rlTitleId` object (`DAT_047afdc0` / `DAT_047e51c0`), its integer field at `+0x10`, virtual slot `+0xd0` (slot26), and virtual slot `+0x90` (slot18). `rlInit` e161 `FUN_02d43ac4` / e173 `FUN_02d648e0` copies `0x250` bytes from typed `rlTitleId *param_3` into static storage and assigns these globals to that copy. The slot14 builder passes the object base to `%s` and `+0x10` to `%d`; actual values/field semantics are unknown.
- **CONFIRMED — category component:** manager slot26 resolves to e161 `FUN_02d8bfe4` / e173 `FUN_02dace00`, which returns `launcherservices` when task field `+0xdf4 == 1`, otherwise `gameservices`.
- **CONFIRMED — manager operation component:** Run #33 decompiled manager vtable slot18: e161 `FUN_02d8697c` (`0329cfc8` slot18) and e173 `FUN_02da7798` (`032bf120` slot18) both return the exact string `presence.asmx/GetPresenceServers`.
- **CONFIRMED — resulting manager candidate shape:** `{rlTitleId string-compatible base field}/{rlTitleId integer at +0x10}/{launcherservices|gameservices}/presence.asmx/GetPresenceServers`. This is the candidate string consumed by the manager Access Info host resolver and wildcard-matched against `Services.ep`; on match it selects record `h`. The contents and semantic names of the two `rlTitleId` fields, runtime category branch, and matching server-provided `ep` value are not yet known, so this is not a complete URL or resolved server route.
- **ROLE SEPARATION:** outer CreateTicketSc3 HTTP-task slot18 is e161 `FUN_02d83d2c` / e173 `FUN_02da4b48`, which returns `task+0xe00`. Its behavior must not be confused with manager Access Info slot18.
- **IMPLEMENTED / TESTED:** APKde commit `9d758a1` added executable-only manager slot18 recovery; Tests #326 (`50234371147`) passed. Run #33 (`50234453175`) completed successfully and published artifact `17199157148` (390.5 KB).
- **UNKNOWN:** numeric config value, exact pattern in a real response `Services.ep`, numeric service-index mapping, and whether the same candidate components are used by the per-service refresh-task role. No method/endpoint mapping for the per-service refresh task should be inferred from this manager vtable result.

**Next:** inspect per-service refresh-task slots13/18 using the targeted extractor added in `02d9125`; then follow all readers/owners of the outer response buffer and its shared backing globals. No server implementation changes.


### 14.20 Manager Access Info refresh is initialized for native service index 0

The Run #32 artifact `17197300960` includes matching `GameTransactionSessionMgr::InitManager(int)` bodies for both engines:

- **CONFIRMED — e161:** `InitManager` at `027b0a78` resets `DAT_047972f8` to `0` and then calls `FUN_02d8d4ac(&DAT_047972f8)` when the Access Info record is not valid and the state permits refresh.
- **CONFIRMED — e173:** `InitManager` at `027ceb90` resets `DAT_047cc6f8` to `0` and then calls `FUN_02dae2c8(&DAT_047cc6f8)` under the matching conditions.
- **CONFIRMED — task propagation:** e161 `FUN_02d8d4ac(int *param_1)` and e173 counterpart `FUN_02dae2c8` read `*param_1` and write it to the refresh task's `+0xdf0` service-index field. In these `InitManager` call sites, the pointed value is explicitly set to zero immediately beforehand. Therefore this manager-initialization refresh path is for native service index `0` in both builds.
- **CONFIRMED — ticket source for this path:** the constructor serializes `ticket` from the per-service ticket array base plus `serviceIndex * 0xf00` (`DAT_047950b8` e161 / `DAT_047ca4b8` e173); with this call site's index `0`, it selects the base entry.
- **LIMIT:** this proves the service index for this manager-initialization refresh path only. It does not identify the semantic name of index 0, prove indices used by other transaction task classes, or map `Services.ep` strings to numeric indices. The `InitManager(int)` argument is not this service index; it rejects nonzero input before the shown initialization path.

**Next:** after Run #33 resolves manager slot18, compare its route identity with the per-service refresh task's distinct slot13/slot18 targets and trace the service-index source for non-manager transaction task constructors. Static Ghidra evidence only; no runtime protocol wire format or Online success claim.


### 14.21 Per-service Access Info response handler fields (Run #32)

Run #32 artifact `17197300960` decompiles the per-service refresh-task success handler in both builds: e161 vtable slot19 `FUN_02d8cee8`; e173 slot19 `FUN_02dadd04`. These are distinct from the outer CreateTicketSc3 slot19 parser.

- **CONFIRMED — generic HTTP envelope:** the shared HTTP response handler first parses the top-level `Status` integer and `Error` metadata (`Code`, `CodeEx`, `Context`, `Location`, `Msg`). When `Status == 1`, it dispatches the parsed property-tree root to the task's slot19 success handler; otherwise it invokes slot20 failure handling. The per-service handler receives that parsed root at its `param_3` and starts from the property list at `param_3 + 0x30`.
- **CONFIRMED — successful assignment branch:** slot19 searches for `Route`, then a child `assignedServer`. Under `assignedServer`, it reads:
  - `port`: parsed with `%d` and stored at Access Info record offset `+0x84`.
  - `id`: parsed with `%d` and stored at record offset `+0x80`.
  - `url`: value string copied to the record start (maximum 127 bytes plus terminator in this handler).
  - `serviceAccessToken`: value string; `strlen` must be strictly less than `0x801` (maximum accepted length 2048 bytes), copied to record offset `+0x88`.
  - The handler also calls e161 `FUN_02d58f58` / e173 `FUN_02d79d74` to copy/process part of the `assignedServer` subtree into record offset `+0x88c`; the exact meaning of that additional substructure is UNKNOWN.
- **CONFIRMED — success validation:** the assignment handler requires valid integer parsing for `port` and `id`, non-null value nodes for `url` and `serviceAccessToken`, the token length bound above, and non-empty resulting `url` and token buffers. On success it writes `*param_4 = 0` and returns `1`. No explicit numeric range validation for port/id is visible in this helper beyond integer parsing.
- **CONFIRMED — delay branch:** when the route/assignment path is not present, the handler also recognizes a `Delay` object with `reason` and `delaySeconds`. `delaySeconds` must parse as an integer. Recognized, case-sensitive reason values are:
  - `NO_SERVER_AVAILABLE`: result code `2`, boolean return `0`.
  - `GEO_MOVE`: stores `delaySeconds` through the pointer at task `+0xe08`, result code `1`, boolean return `1`.
  - `NO_SERVERS_INGRESS`: result code `3`, boolean return `0`.
  Unknown reasons or malformed/missing required values fall through to failure (`*param_4 = -1`, return `0`). The names are confirmed wire values; their higher-level retry/business semantics are not inferred here.
- **CONFIRMED — engine parity:** e161 and e173 slot19 bodies use the same `Route.assignedServer` / `Delay` field names and control flow, with engine-specific helper addresses. This is stronger than the earlier legacy e173-only note: both V2 engines now have direct parser evidence from the same Run #32 artifact.
- **LIMIT — raw wire encoding:** the native code parses a memory-backed property tree and strips a namespace prefix before some name comparisons. This proves the field names and value handling but not whether the server must serialize JSON, XML, or another format, nor all casing/namespace rules. `Status`/`Error` are handled by the shared HTTP layer; `Route`/`Delay` are consumed by this per-service slot19 handler. Do not confuse this response with CreateTicketSc3's `Result` envelope.


### 14.22 Manager Access Info operation component (Run #33)

Run #33 (`50234453175`) completed successfully on APKde commit `9d758a1`; artifact `GhidraOptionXrefs` id `17199157148` (390.5 KB). e161/e173 manager Access Info vtable slot18 independently decompiles to the same literal `presence.asmx/GetPresenceServers`. Combined with slot14's `%s/%d/%s/%s` candidate builder and slot26 category selection, the manager-side candidate has the grounded shape `%s/%d/<launcherservices|gameservices>/presence.asmx/GetPresenceServers`, which is compared with `Services.ep` by manager slot13 and resolves to `h` on match. The config base and integer contents, actual category branch, exact `ep` value, and full URL remain unknown. This proves an operation component for the manager Access Info lookup only; do not transfer it to the distinct per-service refresh-task vtable.

**Next:** recover manager slot18 and per-service slots13/18 with the pending Ghidra runs; map the exact `Services.ep` candidate identity and nonzero service-index sources; finish outer `+0xe88` buffer ownership. Endpoint path, method, request body encoding, and runtime server compatibility remain unresolved. This is static evidence only; do not implement Custom Server routes yet.


### 14.23 Focused per-service route and response-buffer ownership export (Run #34 pending)

- **TEST:** APKde Tests #328 (`50235508139`) completed/success on commit `8e2ed19`.
- **IMPLEMENTED (analysis tooling only, commit `8e2ed19`):** the Ghidra exporter now includes the persistent response-state and response-buffer globals in each engine's Access Info XREF scan: e161 `DAT_047957c0` / `DAT_04795e00`, e173 `DAT_047cabc0` / `DAT_047cb200`. It also attempts to decompile assigned-server subtree helper functions e161 `FUN_02d58f58` and e173 `FUN_02d79d74`.
- **RUN:** Ghidra Run #34 (`50235787665`) completed/success on APKde `main` commit `3215935`; artifact `GhidraOptionXrefs` id `17200645370` (391.9 KB). Both engines' per-service slot13/18 targets decompiled successfully. Response-buffer/state global XREFs and both assigned-server subtree helpers were exported.
- **CONFIRMED — XREF scope:** persistent state/buffer globals are passed from `_INIT_126` into manager Access Info init in both engines; the XREF set did not establish later ownership/destruction of the grow buffer. Keep `+0xe88` lifetime/ownership open.
- **NEXT:** inspect the now-recovered per-service slot13/18 and `+0x88c` helpers (documented in §§14.27–14.28), then dispatch the method-helper follow-up on latest main. No Worker/Supabase/client/APK/native-runtime changes.


### 14.24 Per-service refresh request configuration — partial e161 evidence

The Run #33 export (`17199157148`) contains the full e161 per-service refresh constructor `FUN_02d8d4ac` and its request configuration helper `FUN_02d795c4`:

- **CONFIRMED — constructor config tuple:** `FUN_02d8d4ac` initializes adjacent stack values `local_50=1`, `local_4c=2`, and `local_48=0`, then calls `FUN_02d795c4(this, local_78)` before adding the `ticket` field. The task's service-index and config fields are separately set at `+0xdf0` and `+0xdf4`.
- **CONFIRMED — e161 helper interpretation:** `FUN_02d795c4` reads the integer at its second argument `+0x2c` (the constructor's `local_4c=2`) and passes method selector `2` to `FUN_02cfbdb0`. With the adjacent byte `local_50=1`, it adds `Content-Type: application/x-www-form-urlencoded; charset=utf-8` unless the request already has that header. The constructor then separately adds the body field `ticket` from its service-indexed buffer.
- **LIMIT — HTTP verb / full body:** method selector `2` has not yet been mapped to a literal HTTP verb because `FUN_02cfbdb0` itself is not decompiled in the artifact. The helper may also append an optional string from its argument layout; for this constructor the corresponding pointer is null. The evidence supports the selector value and content type, not a claim of POST/PUT or the complete body serialization.
- **CROSS-ENGINE LIMIT:** e173 `FUN_02dae2c8` passes the same tuple (`local_50=1`, `local_4c=2`, `local_48=0`) to `FUN_02d9a3e0`, then adds the same logical `ticket` field from its service-indexed buffer. The e173 helper body `FUN_02d9a3e0` was not present in Run #33; equivalent header/method interpretation still needs direct export.

**Next:** inspect Run #36 outputs for selector-to-string values, lower-level request setup and body-field append behavior. Do not infer the HTTP verb or serializer semantics until the table and helper bodies are inspected.


### 14.25 Targeted request method-helper export (Run #35 complete)

- **IMPLEMENTED (analysis tooling only):** APKde commit `aa59ece` adds e161 `FUN_02cfbdb0` (request method-selector/task setup) and e173 `FUN_02d9a3e0` (per-service request configuration helper) to the targeted decompilation hints.
- **TEST:** Tests Run #329 (`50236229506`) completed/success on commit `aa59ece`.
- **RUN #35:** Ghidra Run #35 (`50237059759`) completed/success on snapshot `6270bb3`; artifact `GhidraOptionXrefs` id `17199913527` (393.1 KB).
- **CONFIRMED — e161 selector storage:** `FUN_02cfbdb0` stores its `param_2` selector at `netHttpRequest +0x4fc`, then configures/schedules the request. For the per-service refresh constructor this incoming selector is `2`. The function delegates request setup to `FUN_02d012f8`; that lower-level helper's body was not recovered in Run #35.
- **CONFIRMED — e173 selector dispatch/config:** `FUN_02d9a3e0` reads the request config selector at `param_2+0x2c`, accepts values 1, 2, and 3, and forwards the selected integer to `FUN_02d1cbcc` (selector 1 or 3 explicitly; otherwise 2). With the constructor tuple, the selected value is `2`. Its body has the same shape as the e161 helper and conditionally adds `Content-Type: application/x-www-form-urlencoded; charset=utf-8` when the config flag is set and the header is not already present; it also stores the optional request-data node/pointer into task state. The `FUN_02d1cbcc` body is not yet recovered.
- **CONFIRMED — selector-indexed text table exists:** the HTTP-base slot12 response/signature path e161 `FUN_02d8bb80` / e173 `FUN_02dac99c` reads `netHttpRequest +0x4fc`, uses it to index pointer tables `DAT_0338bfd8` / `DAT_033ae918`, and incorporates the pointed-to string into request-associated digest/validation material. This is strong evidence that the selector indexes a textual method-like value, but the actual table strings have not yet been exported; do not label selector `2` as GET/POST/PUT yet.
- **LIMIT:** Run #35 does not prove a literal HTTP verb, exact request-body serialization or form escaping. It also predates the later field-append helper export hints in commit `9a3fca3`.

**Next:** run the latest exporter after Tests #332 to read both method tables, recover e161 `FUN_02d012f8` / e173 `FUN_02d1cbcc`, and inspect e161 `FUN_02cfcd00` / e173 `FUN_02d1db1c` field serializers. Keep body and method semantics open until those results are available.


### 14.26 Access Info URL assembler and manager route template (Run #33)

Run #33 artifact `17199157148` also decompiles the shared Access Info vtable slot16 URL assembler:

- **CONFIRMED — shared implementation:** e161 `FUN_02d78de4` and e173 `FUN_02d99c00` are slot16 on both the manager Access Info task vtable and the per-service refresh-task vtable.
- **CONFIRMED — assembly sequence:** slot16 calls the current task's slot13 (`vtable +0x68`) to get a host into a 128-byte local buffer, then calls slot14 (`vtable +0x70`) to produce a path into a 256-byte local buffer. It calls slot11 (`vtable +0x58`) as a boolean: nonzero selects literal `https://`, zero selects `http://`. It formats the final URL string as `"%s%s/%s"` (scheme prefix + host + slash + path). If host/path generation or length validation fails, it writes an empty output string.
- **CONFIRMED — manager URL template:** manager slot13 performs the `Services.ep` wildcard host lookup and returns matching `h`; manager slot14 builds `%s/%d/%s/%s`; manager slot18 returns `presence.asmx/GetPresenceServers`. The resulting manager URL template is therefore `https://{h}/{configBase}/{configInteger}/{category}/presence.asmx/GetPresenceServers` or the corresponding `http://` form according to slot11. `category` is `launcherservices` or `gameservices` according to slot26/task `+0xdf4`.
- **LIMIT:** `{configBase}`, `{configInteger}`, actual `category` branch, `Services.ep` match and selected host are runtime/server-provided or configuration-dependent values not yet recovered. This is a grounded URL template, not a full literal endpoint for deployment.
- **PER-SERVICE ROLE SEPARATION (resolved in Run #34):** the per-service task shares slot14 and slot16 implementations but has distinct slot13/18 methods. Slot18 e161 `FUN_02dce96c` / e173 `FUN_02df0700` returns `Conductor.asmx/Route`. Slot13 e161 `FUN_02dce7c8` / e173 `FUN_02df055c` performs its own host selection. Do not substitute the manager's `presence.asmx/GetPresenceServers` operation or the manager slot13 host fallback for these methods.

**Next:** inspect Run #36 for the selector string table, lower-level dispatch helpers and request-field serializers. HTTP verb, exact config values and complete wire serialization remain open until that artifact is reviewed.


### 14.27 Per-service Conductor URL template and Services host-map flow (Run #34)

Run #34 (`50235787665`) completed successfully on APKde commit `3215935`; artifact `GhidraOptionXrefs` id `17200645370` (391.9 KB). Per-service refresh-task slot13/18 bodies are present in `launcherV2/assets/engine/e161.bin/ros-access-info-vtable-functions.c` and the corresponding e173 file.

- **CONFIRMED — per-service operation component:** e161 slot18 `FUN_02dce96c` and e173 slot18 `FUN_02df0700` both return the literal `Conductor.asmx/Route`.
- **CONFIRMED — per-service host resolver:** e161 slot13 `FUN_02dce7c8` uses `DAT_04797bb8` with count `DAT_047afe18`; e173 slot13 `FUN_02df055c` uses `DAT_047ccfb8` with count `DAT_047e5218`. Each calls the shared slot14 builder to produce a candidate, wildcard-compares that candidate against each record's `ep` at record offset `+0x40`, and when matched copies the record's `h` value from the record start as hostname.
- **CONFIRMED — fallback host differs from manager:** when no pattern matches (or path creation fails), the per-service resolver uses domain selector `FUN_02d4b198` (e161) / `FUN_02d6bfb4` (e173) and formats `conductor-%s.ros.rockstargames.com`. Recognized selector strings in both engines are `rage`, `dev`, `cert`, `prod`, `cert2`, `ci-rage`; when selector is `-1`, an engine-specific configured string table is used. This fallback is not the manager's `-rosHost`/default fallback.
- **CONFIRMED — Services-to-global-map data flow:** outer CreateTicketSc3 final response consumer e161 `FUN_02d815d0` / e173 `FUN_02da23ec` copies the parsed Services records from `param_1 + 0x10e` into global table `DAT_04797bb8` / `DAT_047ccfb8`. It takes the parsed count from `param_1[0x10d]`, caps it at `0x20` (32), copies records at stride `0x140`, and sets global count `DAT_047afe18` / `DAT_047e5218` to that capped count. Thus the host-resolver table used by the per-service `Conductor.asmx/Route` task is populated directly from the CreateTicketSc3 `Services` response records. The record's `ep` pattern at `+0x40` and `h` at offset `+0` are the same fields consumed by slot13.
- **CONFIRMED — per-service URL path:** slot14 is shared with the manager and formats `%s/%d/%s/%s` using the `rlTitleId` string-compatible base field, integer at `rlTitleId +0x10`, category from slot26 (`launcherservices` when task `+0xdf4==1`, otherwise `gameservices`), and this role's slot18 `Conductor.asmx/Route`. Slot16 then chooses `https://` if slot11 returns nonzero, otherwise `http://`, and formats `scheme + selectedHost + "/" + path`.
- **GROUNDED PER-SERVICE URL TEMPLATE:** `https://{selectedHost}/{rlTitleId string-compatible base field}/{rlTitleId integer at +0x10}/{launcherservices|gameservices}/Conductor.asmx/Route` or the `http://` variant. `selectedHost` is chosen by matching the candidate path against `Services[].ep` and returning corresponding `Services[].h`; if there is no match, use `conductor-{domain}.ros.rockstargames.com`.
- **LIMIT:** the actual config base string, integer, category branch, matching `ep` record, and final host are data-dependent and not recovered as one runtime literal. Slot11 is only confirmed as a boolean scheme selector here; no stronger semantic name is inferred. This is a verified URL template, not a live endpoint test.

**Next:** use Run #36 to resolve method selector 2 and request-field serialization; separately inspect `+0x88c` subtree property name, trace response-buffer `+0xe88` allocation/ownership, and map nonzero service-index callers. No Custom Server implementation until the request contract is sufficiently complete.


### 14.28 Assigned-server `+0x88c` subtree helper — partial behavior (Run #34)

Run #34 exports e161 `FUN_02d58f58` and e173 `FUN_02d79d74`, both called by per-service slot19 while filling the Access Info record at `+0x88c`.

- **CONFIRMED:** both helpers traverse a parsed property-tree node list. They normalize namespace prefixes by stripping text before `:` for the first key comparison; the first comparison is case-insensitive, subsequent comparisons are case-sensitive. They require a candidate node with a nonzero integer type/flag at `param_2+0x40`, a non-null value string at node field `+0x38`, and parse that value using `sscanf("%d")` into the helper's first argument. They return true only when that parse succeeds.
- **LIMIT:** the callsite passes a property-name literal by pointer (`DAT_00161e50` e161 / `DAT_00162078` e173), not an inline string in the pseudocode excerpt. The semantic name and meaning/unit of the value copied into record `+0x88c` remain unknown; do not invent a wire field name from the destination offset.
- **PARITY:** the e161/e173 helper algorithms match apart from engine addresses and the property-name constant.

**Next:** resolve the two property-name constants using string-data export or a focused Ghidra string/XREF read. Keep this supplemental assignedServer field separate from the confirmed `port`, `id`, `url`, and `serviceAccessToken` fields.


### 14.29 URL prefix data provenance — `rlTitleId` object (Run #34 cross-check)

The prefix arguments used by the shared Access Info slot14 builder are not arbitrary config strings. In both builds, Ghidra types `rlInit` as `rage::rlInit(sysMemAllocator*, netSocket*, rlTitleId*, unsigned int)`:

- e161 `rlInit` `FUN_02d43ac4` copies `0x250` bytes from `param_3` to static storage at `DAT_0479220a`, then sets `DAT_047afdc0 = &DAT_0479220a`.
- e173 `rlInit` `FUN_02d648e0` copies `0x250` bytes from `param_3` to static storage at `DAT_047c760a`, then sets `DAT_047e51c0 = &DAT_047c760a`.
- Slot14 passes the object base as the first `%s` argument and reads the 32-bit value at object `+0x10` as the `%d` argument. This supports a dynamic path prefix `{rlTitleId string-compatible base field}/{rlTitleId integer at +0x10}`.
### 14.30 Per-service request field append helpers — export expanded

- **CONFIRMED — callsites (Run #34 artifact `17200645370`):** e161 per-service refresh constructor appends `ticket` through `FUN_02cfcd00(task+0xa0, "ticket", value, length)`; e173 uses `FUN_02d1db1c(task+0xa0, "ticket", value, length)`. Both values come from the service-indexed ticket buffer.
- **IMPLEMENTED (analysis tooling only):** APKde commit `9a3fca3` added these helpers to decompilation hints; Tests #330 (`50238049708`) passed. Commit `e38d3bf` added export of the selector-indexed method-string pointer tables at e161 `DAT_0338bfd8` and e173 `DAT_033ae918` into `ros-http-method-table.tsv`; Tests #331 (`50238536548`) passed.
- **RUN #35 LIMIT:** artifact `17199913527` does not include the serializer hints from `9a3fca3` or method-table TSV export from `e38d3bf`; its success does not resolve the body encoding or method string.
- **IMPLEMENTED (analysis tooling only, commit `2e07ced`):** force-decompile hints were added for e161 `FUN_02d012f8`, e173 `FUN_02d1cbcc`, and both field append helpers, creating a function only when the target address is in executable memory. This avoids depending on Ghidra's prior function discovery.
- **TEST:** Tests Run #332 (`50238643180`) completed/success on commit `2e07ced`.
- **RUN #36:** Ghidra Run #36 (`50238676508`) completed/success on APKde `main` snapshot `2e07ced`; artifact `17200564628` (395.9 KB). Both engines' method table TSVs were generated, and the request setup plus field append helpers were decompiled. However, `.github/workflows/export-ros-option-xrefs.yml` did not yet include the generated `ros-http-method-table.tsv` paths in the upload list, so those values are absent from artifact `17200564628` and selector 2 remains unmapped.
- **CONFIRMED — field append shape:** e161 `FUN_02cfcd00` and e173 `FUN_02d1db1c` validate selector range 1–3, key non-null/nonempty, and request-state flags; they form a prefix with `"%s%s="`, pass that prefix to an append-key helper (e161 `FUN_02cfcdec`, e173 `FUN_02d1dc08`), then pass the value and supplied length to a separate append-value helper (e161 `FUN_02cfd0b0`, e173 `FUN_02d1decc`) when length is nonzero. They increment a field counter at request builder `+0x5dc`. This confirms key/value-based construction, not a JSON object passed directly.
- **CONFIRMED — URL parser path:** e161 `FUN_02d012f8` parses the request URL into scheme, host, optional port, path and query; it recognizes `http://` and `https://`, and parses query components separated by `&` and `=` through `FUN_02cfd310`. This is URL/query parsing and must not be conflated with the form-body value serializer. The e173 wrapper `FUN_02d1cbcc` delegates to URL parser `FUN_02d22114`, which is now added to the next export.
- **UNKNOWN:** the two field-prefix constants' literal values, append-key/value byte transformations, percent-encoding/escaping, exact separator bytes, charset conversion, whether/how the body is flattened into the final HTTP payload, and the selector-indexed HTTP method strings. The confirmed form content-type does not by itself settle those details.
- **TOOLING FIX:** APKde commit `cd10ff5` now includes both `ros-http-method-table.tsv` files in artifact upload and checks they exist before upload. Commit `104c42d` adds append-key/value helper addresses; commit `d2f6559` adds e173 URL parser `FUN_02d22114` and e161 query helper `FUN_02cfd310`.


### 14.31 Run #35 request selector evidence and method-string table XREF

Run #35 (`50237059759`) successfully decompiled the request setup wrappers in both builds:

- e161 `FUN_02cfbdb0` stores its selector in `netHttpRequest +0x4fc`; its per-service constructor passes selector `2`. It configures request state and delegates into `FUN_02d012f8`, which was not decompiled in Run #35.
- e173 `FUN_02d9a3e0` is structurally parallel; its config selector at `param_2+0x2c` is valid for values 1–3 and is passed into `FUN_02d1cbcc`. For the per-service constructor this value is also `2`. Its flag-controlled header behavior adds `application/x-www-form-urlencoded; charset=utf-8` if requested and absent. It stores the optional data node/pointer in task state on success.
- HTTP-base slot12 e161 `FUN_02d8bb80` / e173 `FUN_02dac99c` reads `netHttpRequest +0x4fc` and uses it as an index into `DAT_0338bfd8` / `DAT_033ae918`, then feeds the pointed-to C string into a request-associated digest/validation routine. This proves a selector-indexed text table is consumed, but does not prove its string values are standard HTTP verbs until exported.
- The serializer helpers e161 `FUN_02cfcd00` / e173 `FUN_02d1db1c` are still not in Run #35's snapshot. They are targeted, along with lower-level setup helpers `FUN_02d012f8` / `FUN_02d1cbcc`, by the newest exporter.

**RUN #36 CORRECTION / TESTS:** artifact `17200564628` omitted method-table TSVs even though the run log confirmed they were generated. APKde commit `cd10ff5` now attaches both TSVs and checks for their existence; Tests #336 (`50240224410`) passed. Commit `104c42d` exports append-key/value helpers; Tests #335 (`50240205708`) passed. Commit `d2f6559` exports e173 URL parser `FUN_02d22114` and e161 query helper `FUN_02cfd310`; Tests #337 (`50240390074`) passed. Commit `a0157f6` exports service-index caller XREFs; Tests #334 (`50239954488`) passed.

**RUN #37:** Ghidra Run #37 (`50241133500`) failed in the combined helper-result export step before publishing an artifact. The failure log did not expose the redirected per-engine Ghidra script log, so the exact thrown exception was not captured. Inspection found a likely script defect: after the service-index caller `try-with-resources` closed its writer, `functionWriter` still referenced that closed writer while later helper decompilation continued. APKde commit `b53ca98` restores the main function writer and resets decompile deduplication after that block; Tests #338 (`50242057821`) passed. Commit `7276c5b` adds tail-log diagnostics for future export failures; Tests #339 (`50242081978`) was queued/running at this note. New Run #38 must validate this fix and publish the requested files before using any result.

**UNKNOWN:** selector 2 literal method string, body value escaping/encoding, separator bytes and final HTTP body serialization remain unresolved until a successful follow-up artifact is inspected.

No native runtime, application, Worker, Supabase or server code changed.


### Response-state/buffer lifecycle export status

- **IMPLEMENTED (analysis tooling only):** APKde commit `f6b403e` adds targeted decompilation hints for e161 lifecycle functions `FUN_02d511e8` and `FUN_02d52b9c`, plus e173 init owner `FUN_02d739b8`; e161 init registers `LAB_02d511e8` through `__cxa_atexit`.
- **TEST:** Tests Run #333 (`50239377669`) passed on `f6b403e`.
- **RUN #36 LIMIT:** Run #36 (`50238676508`) used the earlier snapshot `2e07ced`, so its artifact did not include these lifecycle targets. The next Ghidra run on latest main includes them with method-table and request-serializer outputs.
- **UNKNOWN:** `+0xe88` is confirmed as a global/static `datGrowBuffer*`, but exact cleanup timing, e173 destructor parity, per-request reset/reuse and allocation lifetime remain unresolved.


### 14.32 Service-scoped Authorization header and native service-index use (Run #34)

Run #34 artifact `17200645370` exports matching `GameTransactionBaseHttpTask` methods in e161/e173:

- **CONFIRMED — `ApplyServiceTokenHeader(int)`:** e161 `027b3928` / e173 `027d1a40`. When the task's virtual `UsesGSToken` method (vtable `+0x110`) returns false, the helper treats its integer argument as a service-scoped Access Info selector. It checks whether the manager's current index (`DAT_047972f8` e161 / `DAT_047cc6f8` e173) equals the argument and whether the Access Info state is ready (state `3`, nonempty record base, nonempty token at record `+0x88`). If valid, it builds an Authorization value `RSACCESS token=` + the service's `serviceAccessToken` and passes it to the HTTP request header helper (`FUN_02cfca04` e161 / `FUN_02d1d820` e173). If the task's `UsesGSToken` returns true, it instead reads the global session token at `GameTransactionSessionMgr::Get() +0xc0` and builds `GSTOKEN token=` + that token. Thus both Authorization schemes are directly evidenced, with selection delegated to the task's GSToken virtual method.
- **CONFIRMED — host lookup uses a task-stored index:** e161 `GameTransactionBaseHttpTask::GetUrlHostName` `027b2dd8` / e173 `027d0ef0` reads an integer at `this +0x7c0`, compares it with the manager's current service index, and if the corresponding Access Info record is ready, copies its URL/base field to the host output. Otherwise it returns no selected host so the role-specific fallback can run.
- **CONFIRMED — e161/e173 parity:** both builds use the same logic with independently versioned global addresses and header-helper functions.
- **LIMIT:** this proves that task-local/argument service indices select the matching Access Info entry for host and `RSACCESS` token use. It does not map nonzero index values to semantic service names, establish that every transaction task uses RSACCESS rather than GSTOKEN, or prove that per-service refresh request selector `2` is a service index (the `+0x4fc` method selector is a separate field).

**NEXT EXPORT:** APKde commit `a0157f6` adds caller-reference export for e161 `ApplyServiceTokenHeader` / `GetUrlHostName` (`027b3928` / `027b2dd8`) and e173 counterparts (`027d1a40` / `027d0ef0`); Tests #334 (`50239954488`) passed. Inspect `ros-service-index-callers.tsv` and decompiled callers from the next Ghidra artifact to identify transaction task classes and service-index propagation. Keep `netHttpRequest +0x4fc` distinct from service-index fields.


### 14.33 Outer CreateTicketSc3 `+0xe88` points to a global datGrowBuffer object (Run #34)

Run #34 artifact `17200645370` lets us connect the outer task constructor to the previously identified shared HTTP slot15 reader:

- **CONFIRMED — e161 constructor:** launch-credential task vtable slot24 `FUN_02d848a8` allocates an `rlHttpTask` of `0xe90` bytes, initializes `task +0xe80` and `task +0xe88` to zero, then assigns `task +0xe80 = param_4` and `task +0xe88 = param_5` (decompile around `ros-access-info-vtable-functions.c` 4203–4274). The manager caller e161 `FUN_02d44970` passes `&DAT_047957c0` as param_4 and `&DAT_04795e00` as param_5.
- **CONFIRMED — e173 constructor:** corresponding slot24 `FUN_02da56c4` performs the same `0xe90` allocation and assignments. Its manager caller `FUN_02d6578c` passes `&DAT_047cabc0` and `&DAT_047cb200` respectively.
- **CONFIRMED — buffer type by consumer:** outer HTTP-base slot15 e161 `FUN_02d83ddc` / e173 `FUN_02da4bf8` treats task `+0xe88` as `rage::datGrowBuffer*`, calls `Preallocate`, reads the grow-buffer bookkeeping fields, and appends incoming HTTP response text. Combined with the constructor callsites, the outer CreateTicketSc3 task's `+0xe88` points to global backing object `DAT_04795e00` (e161) / `DAT_047cb200` (e173); it is not an inline response string stored inside the task.
- **CONFIRMED — e161 static initialization:** `_INIT_126` initializes the associated context object at `DAT_047957c0` via `FUN_02d80e3c`, initializes the grow-buffer object `DAT_04795e00` fields (initial bookkeeping includes capacity/size-like value `0x100`, other counters zero, sentinel `-1`), and registers `LAB_02d511e8` via `__cxa_atexit`. This is static/global initialization, not per-task allocation.
- **CONFIRMED — e173 global ownership edge:** the Access Info XREF export records `_INIT_126` writing `DAT_047cb200` and `FUN_02d6578c` passing its address as constructor param_5. Run #34 did not include the full e173 initializer or a named matching cleanup body.
- **LIFETIME LIMIT:** the atexit callback body `LAB_02d511e8` has not yet been exported, and the e173 initializer/cleanup counterpart has not been resolved. We therefore know the buffer is global/static and passed to the outer request, but do not yet claim exact deallocation timing, per-request reset behavior, or whether its internal allocation is reused across all CreateTicketSc3 calls.

**Next:** inspect Run #37 for the e161 atexit/init owner and e173 initializer/cleanup counterpart, then trace any grow-buffer reset/clear operations. Run #37 (`50241133500`) is dispatched on latest main and includes e161 lifecycle targets (`02d511e8`, `02d52b9c`), e173 init owner (`02d739b8`), service-index caller XREFs, method-table TSVs and request append/query helpers.


### 14.35 Outer HTTP response reader appends at current grow-buffer size

Run #36 artifact `17200564628`, e161 `FUN_02d83ddc` and e173 `FUN_02da4bf8`, lines around 605–626:

- **CONFIRMED — append offset:** the shared slot15 reader loads `datGrowBuffer +0x0c` as current used size, computes the needed allocation from `current_size + strlen(response_text) + 1` (with the buffer's flag bit), and calls `rage::datGrowBuffer::Preallocate`.
- **CONFIRMED — memcpy / size update:** when allocation/state checks pass, it copies incoming response text to `buffer_base + current_size`, then writes the new used size as `old_size + copied_length`. If the buffer's NUL-termination flag is set, it writes a terminator at the new end.
- **LIMIT — no reset in this method:** this reader does not zero the used-size field before copying; it appends to the existing size. This confirms append semantics at slot15, but does not prove the buffer persists unreset across distinct requests because a separate reset may occur before this callback.
- **CROSS-ENGINE:** e161/e173 code at the same lines has the same behavior.

**Next:** inspect the lifecycle/reset export and all writes that set `datGrowBuffer +0x0c` to zero, especially before the outer CreateTicketSc3 HTTP task is dispatched. Do not conclude cross-request concatenation until those reset points are ruled out.


### 14.36 Run #37 exporter failure: caller-writer lifetime bug found and corrected

- **RUN RESULT:** Run #37 (`50241133500`) failed in the combined e161/e173 helper-result export step and produced no artifact. The original job redirected each engine's Ghidra script output to a log file but did not print that file when the script failed, so the exact thrown exception was not captured.
- **LIKELY ROOT CAUSE FOUND IN SOURCE:** the new service-index caller export block assigned `functionWriter = callerFunctions` inside a try-with-resources, then closed `callerFunctions` at the end of the block without restoring the main `ros-host-result-functions.c` writer. Subsequent `decompile()` calls could therefore write to a closed stream and throw before the method-table TSV and remaining outputs were generated. This is a source-level diagnosis consistent with the failure order, not a stack trace recovered from Run #37.
- **FIX:** APKde commit `b53ca98` restores `functionWriter = funcs` and resets the `emitted` set immediately after the caller-writer block. Tests #338 (`50242057821`) passed.
- **DIAGNOSTICS:** APKde commit `7276c5b` prints the last 160 lines of the per-engine Ghidra log when the helper export script fails or a required output is missing. Tests #339 (`50242081978`) passed.
- **REGRESSION COVERAGE:** commit `898e12b` adds tests for writer restoration and workflow failure diagnostics. Commit `7434e62` adds `tests/**` to the Tests workflow path filter. Tests #340 (`50242246611`) completed/success on `7434e62`; its uploaded `unittest.log` explicitly shows both `GhidraExportWorkflowTests` cases passed.
- **RUN #38:** Ghidra Run #38 (`50242421832`) completed successfully on APKde `main` commit `e6185b7`; artifact `GhidraOptionXrefs` id `17202358213` (421.7 KB). Both `ros-http-method-table.tsv` files and service-index XREF TSVs were uploaded successfully. Run #37 remains failed/no artifact and is not protocol evidence.

### 14.37 Run #38 — HTTP method table and response-buffer teardown evidence

- **CONFIRMED — method table parity:** artifact `17202358213` contains e161 table `DAT_0338bfd8` and e173 table `DAT_033ae918`. Both map selector `0=INVALID`, `1=GET`, `2=POST`, `3=PUT`, `4=DELETE`, `5=HEAD`; selectors 6–7 have unreadable pointer values and are not assigned meanings.
- **CONFIRMED — per-service verb:** the per-service Access Info refresh setup in e161 `FUN_02cfbdb0` and e173 `FUN_02d9a3e0` supplies method selector `2`. Cross-checking the selector against each engine's recovered method table proves this refresh request uses HTTP `POST` in both engines. Combined with per-service slot18, the operation is `Conductor.asmx/Route` at the previously recovered dynamic URL template; this does not make the template a fixed hostname/path.
- **CORRECTION AFTER CALLSITE REVIEW:** the form content-type and `ticket` fields cannot be attributed to the per-service Conductor request. The recovered `FUN_02cfcd00` / `FUN_02d1db1c` callsites belong to the nested `CreateScAuthToken` and outer `CreateTicketSc3` launch-auth task serializers. The `per_service_refresh_task` body serializer remains unknown; its slot26 targets `02d8bfe4` (e161) and `02dace00` (e173) are unresolved code pointers. Conductor request body/content type are NOT YET PROVEN.
- **CONFIRMED — e161 buffer init/teardown:** e161 `_INIT_126` (`02d515ec`; buffer-related writes inside the initializer include `DAT_04795e00`) initializes the global grow-buffer backing object and registers `LAB_02d511e8` with `__cxa_atexit`. The recovered cleanup function `FUN_02d511e8` calls `FUN_028a5e80(&DAT_04795e00)` before clearing related manager state. This confirms a process/module teardown cleanup path for the e161 backing object; it does not establish per-request reset/reuse semantics.
- **e173 lifecycle limit:** e173 `_INIT_126` (`02d72408`) and XREFs confirm initialization/writes to corresponding backing object `DAT_047cb200`, but this artifact does not provide a directly comparable grow-buffer cleanup body. Do not claim cross-engine destructor parity yet.
- **CONFIRMED — service-index XREF shape:** `ros-service-index-callers.tsv` records data/vtable references rather than direct code callsites. e161 `ApplyServiceTokenHeader` entries include `032770d8`, `03277430`, `03277590`, `032776f0`; `GetUrlHostName` entries include `03277058`, `032773b0`, `03277510`, `03277670`. e173 equivalents include `03299230`, `03299588`, `032996e8`, `03299848` and `032991b0`, `03299508`, `03299668`, `032997c8`. The accompanying caller pseudocode contains no decompiled owners, so task-class names and the values written to task service-index fields remain UNKNOWN.
- **NEXT:** extend the Ghidra exporter to resolve the vtable/data owners around those references and recover the corresponding task Configure/constructor paths; separately identify all writes that reset the global response buffer's used-size field (or reset the task-provided buffer pointer) before the next HTTP response; export the e173 cleanup counterpart; finish field-value transformation/encoding. Keep `netHttpRequest +0x4fc` method selector distinct from transaction task service index `+0x7c0`. No Worker/Supabase/client/APK/native-runtime changes until the contract is complete.
- **PROVENANCE / TESTS:** Ghidra Run #38 id `50242421832`, artifact `17202358213`, APKde `main` commit `e6185b7`; regression Tests #340 id `50242246611` passed before dispatch. See the artifact's per-engine `ros-http-method-table.tsv`, `ros-service-index-callers.tsv`, `ros-host-result-functions.c`, and `ros-access-info-functions.c`.

### 14.38 Run #39 — vtable context and remaining lifecycle XREF targets

- **IMPLEMENTED (analysis tooling only):** APKde commits `7e0abf4` and `10c8e11` add e161 XREF candidate `02d53ed0` and e173 candidates `02d74cec` / `02d72028` to the lifecycle decompile targets. These addresses are XREF locations that pass the shared buffer pointer; their function roles are not assumed.
- **IMPLEMENTED (analysis tooling only):** `ExportRosHostResultXrefs.java` now exports `ros-service-index-vtable-context.tsv` for each engine. For every DATA reference to `ApplyServiceTokenHeader`/`GetUrlHostName`, it emits a bounded qword context window (±0x80 bytes, 8-byte stride), exact-address symbols, pointer symbols and any resolved function names. This is a reconnaissance view only; it does not automatically identify a C++ class or service index.
- **ARTIFACT WIRING:** `.github/workflows/export-ros-option-xrefs.yml` now requires the new TSV for both engines and uploads it. The output uses tab-delimited fields; the earlier workflow/test failures (#341–#348) were from an incomplete output assertion and a duplicated required-path line. The required list is now singular and corrected.
- **TEST:** Tests #349 (`50248284433`) completed/success on APKde commit `d0a45c3`; the writer regression assertion now scopes only the service-index caller-writer block, and the new context exporter test passes.
- **RUN #39 COMPLETE:** Ghidra Run #39 (`50248426331`) completed/success; artifact `17204393953` (434.9 KB). The new per-engine `ros-service-index-vtable-context.tsv` resolves four derived `GameTransactionHttpTask` owners: `HeartBeatGameTransactionHttpTask`, `GetCatalogGameTransactionHttpTask`, `SessionRestartGameTransactionHttpTask`, and `GetBalanceGameTransactionHttpTask`. These classes reference the common `ApplyServiceTokenHeader` and `GetUrlHostName` virtual methods. This maps vtable owners, not numeric service-index values.
- **NEXT:** trace constructor/factory owners for transaction vtables and find writes to task service-index field +0x7c0; recover the Conductor request body without borrowing launch-auth form helpers; continue response-buffer reset and e173 teardown. No Worker/Supabase/client/APK/native-runtime changes.

### 14.40 Run #39 — Conductor route identity and response contract (e161/e173)

- **CORRECTION — per-service slot26:** 02d8bfe4 (e161) / 02dace00 (e173) is not an unresolved serializer. Both bodies return launcherservices when task field +0xdf4 == 1, otherwise gameservices. The same function address is reused by launch-credential HTTP task vtables. This is the service-category getter.
- **CONFIRMED — route operation:** per-service slot18 (02dce96c e161 / 02df0700 e173) returns Conductor.asmx/Route.
- **CONFIRMED — four-part service identity:** shared slot14 (02d83d34 e161 / 02da4b50 e173) formats %s/%d/%s/%s. Components are manager global string, integer at manager state +0x10, slot26 category (launcherservices / gameservices), and slot18 operation (Conductor.asmx/Route). Semantics of the first two components remain unknown.
- **CONFIRMED — host selection:** per-service slot13 (02dce7c8 e161 / 02df055c e173) calls slot14 to build the candidate identity, wildcard-matches it against Services.ep, and returns the corresponding Services.h. If no pattern matches, it constructs conductor-<domain>.ros.rockstargames.com using the ROS domain selector. This is host selection, not request-body serialization.
- **CONFIRMED — response handler parity:** per-service slot19 is e161 FUN_02d8cee8 / e173 FUN_02dadd04. Both parse a Route branch with assignedServer; they read integer port and id, string url, and serviceAccessToken, then copy these values into the Access Info record. Observed record layout: URL at base (bounded to 0x7f bytes), id at +0x80, port at +0x84, token at +0x88 (bounded to 0x800 bytes).
- **CONFIRMED — delay alternatives:** the handler also recognizes Delay.reason and integer delaySeconds. NO_SERVER_AVAILABLE maps to result 2; GEO_MOVE maps to result 1 and stores delaySeconds; NO_SERVERS_INGRESS maps to result 3. Malformed or unrecognized data falls through to failure result -1. This is static client-side parsing evidence, not a live response sample.
- **CONFIRMED — transaction consumption:** GameTransactionBaseHttpTask::GetUrlHostName reads the task service index from this+0x7c0, looks up the corresponding Access Info record, and returns its hostname only when the record is valid. ApplyServiceTokenHeader selects either Authorization: RSACCESS token=<service token> from the per-service record or Authorization: GSTOKEN token=<session manager token> based on a task virtual predicate.
- **UNKNOWN:** numeric values written to +0x7c0 by each transaction task constructor/factory remain unmapped. Conductor POST is confirmed, but its request body and Content-Type remain unknown. Do not attribute launch-auth form helpers to Conductor without a callsite.
- **PROVENANCE:** Run #39 50248426331, artifact 17204393953; both engines' ros-access-info-vtable-functions.c and ros-access-info-functions.c.
- **PARALLEL MANAGER HOST SELECTOR:** manager_access_info_task slot13 (`02d8c014` e161 / `02dace30` e173) also calls slot14, wildcard-matches the same Services.ep table and returns matching Services.h. Its no-match fallback is different from the per-service path: the manager-level e161 initialization registers the option key `rosHost`; slot13 uses its configured value when nonempty, otherwise the hard-coded `roscaelifer.thevakhovske.eu.org`, and may combine it with a manager prefix at state `+0x20c`. Keep this separate from the per-service fallback `conductor-<domain>.ros.rockstargames.com`.


### 14.41 Runs #40–#41 — transaction vtable code owners / service-index assignment

- **TOOLING:** APKde commits `cffa6bd` and `7f36070` added `ros-service-task-vtable-xrefs.tsv`. The corrected exporter now stores both each C++ transaction vtable symbol/start and its object-facing ABI address point, then resolves references to the address point. For the two custom Access Info task tables, start and address point are the same. It records reference type/address and containing-function owner, then decompiles non-thunk code owners.
- **TESTS:** Tests #350 (`50264932585`) passed on `cffa6bd`; Tests #351 (`50265012896`) passed on delimiter-corrected commit `7f36070`.
- **RUN #40 FAILED BEFORE GHIDRA:** Run #40 (`50265421218`) stopped in the shell step before either Ghidra analysis/export began. The required-output loop had a doubled continuation backslash before `ros-service-task-vtable-xrefs.tsv`, causing Bash syntax error; no artifact was produced and Run #40 contributes no native evidence. Commit `52e2ab8` corrected the workflow continuation. Tests #352 (`50265922889`) passed on that fix. Tests #353 (`50265970084`) then failed only because the new assertion counted upload-list occurrences of the same filename; commit `c6e0ce5` scoped the assertion to the `$out` required-path entry, and Tests #354 (`50266012357`) passed.
- **RUN #41 COMPLETE:** Ghidra Run #41 (`50266260213`) completed/success on APKde `main` commit `0f3edf4`; artifact `17211829733` (`GhidraOptionXrefs`, 436.9 KB). It correctly exposed the manager (`0329cfc8` e161 / `032bf120` e173) and per-service refresh (`0329fe30` / `032c1f88`) custom Access Info task table references and owners. The per-service table has the recovered slots 13–19 (host selection, route identity, HTTP response read, `Conductor.asmx/Route`, response handler).
- **RUN #41 TRANSACTION-XREF CORRECTION:** the four values originally scanned (`03277058`, `032773b0`, `03277510`, `03277670` e161; `032991b0`, `03299508`, `03299668`, `032997c8` e173) are the `GetUrlHostName` virtual-method cells in their respective vtables, not vtable starts or object-facing vptr values. The zero-reference counts therefore do not show that constructors lack vtable references; this was a target-address error in Run #41.
- **CONFIRMED TRANSACTION ABI ADDRESS POINTS:** context rows show each derived vtable symbol at the `offset-to-top` entry, followed by RTTI at +8 and its object-facing address point at symbol +0x10. e161 symbol → address point: HeartBeat `03276fe0 → 03276ff0`; GetCatalog `03277338 → 03277348`; SessionRestart `03277498 → 032774a8`; GetBalance `032775f8 → 03277608`. e173: HeartBeat `03299138 → 03299148`; GetCatalog `03299490 → 032994a0`; SessionRestart `032995f0 → 03299600`; GetBalance `03299750 → 03299760`. The two custom Access Info tables remain start=address point.
- **OFFSET CAUTION:** manager Access Info task initialization installs a secondary Access Info vptr at its object `+0x7c0`. This is distinct from `GameTransactionBaseHttpTask::GetUrlHostName`, which reads an integer service index at its own `this+0x7c0`; do not treat the manager task's secondary-vptr write as a transaction service-index assignment.
- **EXPORTER FIX / TEST:** APKde commits `30ab989`, `cc01dc0`, and `7000d6c` revise the exporter to resolve actual address points and retain both start and address-point columns. Tests #355 (`50278800401`), #356 (`50278878404`), and #357 (`50279154329`) passed; #357 passed on target address-point mapping commit `7000d6c`.
- **RUN #42 FAILED — SCRIPT SYNTAX, NO ARTIFACT:** Ghidra Run #42 (`50279243402`) on commit `7000d6c` failed before e161 export because the Java exporter had an extra closing brace after the transaction-vtable TSV block. This prematurely closed the surrounding scope and caused Java parse errors in the following Access Info export code. No artifact/native evidence was produced.
- **FIX / TEST:** APKde commit `3747096` removes the extra brace and duplicate export log line and corrects the TSV header's first Java tab escape. Tests #358 (`50279900269`) completed/success on this commit; test suite and native-reconstruction compile/test steps passed.
- **RUN #43 COMPLETE:** Ghidra Run #43 (`50280032254`) completed/success on APKde `main` commit `3747096`; artifact `17219737763` (`GhidraOptionXrefs`, 445.0 KB). Both e161/e173 XREF TSVs now resolve all four transaction ABI address points. DATA references are in transaction-producing owners: e161 `SendHeartBeat` `027b2560`, `FUN_027a6bbc` (GetCatalog), `TriggerSessionRefresh` `027b29a4`, `TriggerGetBalance` `027b1154`; e173 `SendHeartBeat` `027d0678`, `FUN_027c4b78` (GetCatalog), `TriggerSessionRefresh` `027d0abc`, `TriggerGetBalance` `027cf26c`. Each owner has two refs (DATA install + READ/use), and the run log records successful decompilation.
- **RUN #43 EXPORT LIMIT:** `ros-service-task-vtable-xrefs.tsv` is complete, but `ros-service-index-callers.c` is header-only. The task-owner decompilations are routed into the large shared `ros-host-result-functions.c` output, not a dedicated task-owner file; the current artifact inspection has not yet established the actual constructor/factory assignments to transaction `+0x7c0`. Therefore numeric service-index mapping remains UNKNOWN. Next isolate/read the eight owner bodies from that shared output (or adjust exporter to write a dedicated owner file) and trace their allocation/constructor paths. Keep manager Access Info secondary vptr `+0x7c0` distinct from the transaction integer field. Conductor body/Content-Type and response-buffer lifecycle remain independent unknowns. No Worker/Supabase/client/APK/native-runtime modifications. Provenance: Run #43 artifact `17219737763`; Run #42 failed without artifact.

### 14.39 Run #38 body-helper review — form field encoding scope and Conductor boundary

- **CONFIRMED — field builder parity:** e161 `FUN_02cfcd00` and e173 `FUN_02d1db1c` append a parameter separator (`&` when a prior field exists), the key, `=`, then the value, and increment the field count. They accept HTTP method selectors 1–3 and require the alternate body-mode bit1 to be clear.
- **CONFIRMED — conditional value encoder:** e161 `FUN_02cfd0b0` / raw append `FUN_02cfcdec`, and e173 `FUN_02d1decc` / raw append `FUN_02d1dc08`, implement the same behavior. If bit3 of the request-builder mode byte at builder offset `+0x6a0` (parent task offset `+0x740` when the builder is `this+0xa0`) is set, spaces become `+`, `[A-Za-z0-9._~-]` are copied unchanged, and other bytes are percent-escaped as `%hh` using lowercase hex. If bit3 is clear, the helper raw-appends the value. The setter/activation state for a particular request remains unproven.
- **CALLSITE SCOPE:** recovered calls are in the child `CreateScAuthToken` body (fields `ticket`, `audience=Game`, `ttlminutes`, `userdata`) and outer `CreateTicketSc3` launch-auth body (fields `ticket`, `platformName=pcros`, `nickname`, `launchToken`, optional `fuzzyBuild`, `email`). The generic HTTP setup helper (`FUN_02d795c4` / e173 counterpart) adds `Content-Type: application/x-www-form-urlencoded; charset=utf-8` only when its request-config flag asks for it. Do not infer that every request uses this header or encoder mode.
- **NOT THE CONDUCTOR CONTRACT:** no direct callsite to these form-field helpers was found in the recovered `per_service_refresh_task` vtable functions. Its request body and content-type remain unknown pending slot26/body-method recovery. The confirmed `POST` verb for `Conductor.asmx/Route` stands independently.
- **RUN #39 VTABLE OWNERS:** the four class owners above are present in both e161/e173 context outputs; numeric service-index values and their assignment points remain unresolved. The added lifecycle candidate bodies did not reveal a direct reset of response buffer size at `datGrowBuffer +0x0c` or an e173 destructor equivalent for the global buffer.



### 14.42 Run #44 — Conductor request body and Content-Type recovered (e161/e173)

- **CORRECTION TO 14.37 / 14.40:** The earlier statement that the per-service `Conductor.asmx/Route` body and Content-Type were unknown is superseded by direct owner-function evidence in Ghidra Run #44 (`50305823516`), artifact `17231207863`. The missing callsite was not in the per-service task's virtual methods; it is in the function that creates and queues the `per_service_refresh_task` instance.
- **OWNER / CLASS LINK:** e161 `FUN_02d8d4ac` installs `PTR_FUN_0329fe30` (the `per_service_refresh_task` vtable) and dispatches the task through `FUN_02d6eda4`. e173 `FUN_02dae2c8` installs `PTR_FUN_032c1f88` and dispatches through `FUN_02d8fbc0`. The vtable-owner XREF rows in `ros-service-task-vtable-xrefs.tsv` link these owners to the per-service task table.
- **CONFIRMED VERB:** Both owners initialize request-config `local_4c = 2`, then pass that structure to e161 `FUN_02d795c4` / e173 `FUN_02d9a3e0`. Those helpers pass the selector to the HTTP setup routine, which writes it to the request method field at `+0x4fc`. The recovered method table maps `2 = POST`; this independently confirms the Conductor call uses POST.
- **CONFIRMED CONTENT-TYPE:** Both owners set `local_50 = 1`. In the request-config layout, this is `param_2[5]`, which the generic setup helper checks before adding `Content-Type: application/x-www-form-urlencoded; charset=utf-8` when the header is not already present. e161 helper `FUN_02d795c4` and e173 helper `FUN_02d9a3e0` contain the same branch. The content type is therefore proven for this per-service Conductor request, not merely inferred from another launch-auth task.
- **CONFIRMED BODY FIELD:** After request setup, e161 owner calls `FUN_02cfcd00(this + 0xa0, "ticket", ticket, strlen(ticket))`; e173 owner calls `FUN_02d1db1c(this + 0xa0, "ticket", ticket, strlen(ticket))`. The value is selected from the service-indexed ticket buffer (`DAT_047950b8 + index*0xf00` in e161; `DAT_047ca4b8 + index*0xf00` in e173), gated by the corresponding per-service availability flag. The field helper appends the key, `=`, and value to the request builder. This proves an explicit `ticket` body field; do not yet claim that no additional fields can be added elsewhere in the request pipeline.
- **ENCODING LIMIT:** The shared field helper percent-encodes values only when request-builder mode bit3 is set; otherwise it raw-appends. The setter/initial value of this bit for the Conductor task is not shown by this owner pseudocode. Preserve that as UNKNOWN rather than assuming URL-encoding behavior from the Content-Type alone.
- **CURRENT CONTRACT DELTA:** `Conductor.asmx/Route` is now statically evidenced as POST with form-urlencoded Content-Type and an explicit `ticket` field. A live wire capture, complete final body bytes/encoding, and exact semantics of the service identity's first two components remain unknown. Provenance: Run #44 artifact `17231207863`, files `ros-transaction-task-owner-functions.c`, `ros-service-task-vtable-xrefs.tsv`, `ros-host-result-functions.c`; e161/e173 owner bodies agree.
- **NEXT:** resolve the Conductor request-builder mode-bit initialization and check whether any additional body fields are appended after the `ticket` call. Keep this separate from Run #45's HeartBeat transaction Configure/service-index investigation.


### 14.43 Run #45 — HeartBeat service-index mapping completed (e161/e173)

- **RUN / ARTIFACT:** Ghidra ROS Option Xrefs Run #45 (`50350938989`) completed/success on APKde `main` commit `75ece3d`; artifact `17252381225` (`GhidraOptionXrefs`). The updated exporter includes direct Configure callees for transaction-task owners in both engine payloads.
- **HEARTBEAT TEMPLATE PATH:** e161 `SendHeartBeat` at `027b2560` calls `rage::rlTaskBase::Configure<HeartBeatGameTransactionHttpTask,...>` at `027b28a4`. e173 `SendHeartBeat` at `027d0678` calls the matching template at `027d09bc`. Both template bodies call `GameTransactionBaseHttpTask::Configure(param_1,param_2,param_3,param_4)` and only continue with response-pointer setup when that call succeeds.
- **BASE FIELD WRITE:** the e161 base Configure body at `027b2f88` and e173 body at `027d10a0` are equivalent: return failure if the first integer argument is nonzero; otherwise write integer `0` to task `this+0x7c0` and copy the second integer argument to `this+0x7c4`.
- **HEARTBEAT ARGUMENT / RESULT:** both `SendHeartBeat` owners pass the manager state field `GameTransactionSessionMgr +0x10` as the first Configure argument. Therefore a successful HeartBeat Configure requires that field to be zero, and writes transaction service index `0` to task `+0x7c0`. This closes the HeartBeat gap; it does not add a second/nonzero index.
- **FOUR TRANSACTION CLASSES:** combined with the previously recovered callsites, HeartBeat, GetCatalog, SessionRestart, and GetBalance all configure transaction service index `0` on their successful paths in both e161 and e173. For SessionRestart/GetBalance, the same manager `+0x10` state must be zero; otherwise base Configure fails. This is the complete mapping for the four recovered transaction classes, not a claim that every possible ROS service in the engine uses index 0.
- **PROVENANCE:** Run #45 artifact `17252381225`, files `ros-transaction-task-owner-functions.c` and both `e161-v2-host-result.log` / `e173-v2-host-result.log`; direct Configure-callee export succeeded for both engines. Run #44 owner evidence remains in artifact `17231207863`.
- **NEXT:** use this closed four-class service-index mapping alongside the Conductor `POST`/form-body evidence to write the first consolidated Launcher V2 GWSC protocol contract; keep unresolved ticket encoding, other request fields and response-buffer lifecycle explicitly marked unknown.
