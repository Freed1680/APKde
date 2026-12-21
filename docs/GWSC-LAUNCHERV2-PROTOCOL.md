# Launcher V2 GWSC — Client-Observed Protocol Contract

**Status:** Working protocol specification, based on static analysis of the original launcherV2.apk.
**Source of truth:** Freed1680/APKde, branch main; original V2 payloads assets/engine/e161.bin and assets/engine/e173.bin.
**APK identity:** SHA-256 496cf8444b026ad5d7ff065e629161bedd48fe952ff19991550c969b23e31744, package com.thegwchr.fuzzy, arm64-v8a.

This document describes what the original Launcher V2 client demonstrably sends, selects, and parses. It is not recovered GWSC server source code and is not a live packet capture. Claims are separated into confirmed behavior and unresolved behavior so that a replacement server is not built around guesses.

## 1. Evidence labels

- **Confirmed:** direct callsite/control-flow evidence in both e161 and e173, or a direct function body plus an independently recovered caller.
- **Partial:** part of the data flow is recovered, but the complete wire representation or semantic meaning is not.
- **Unknown:** current artifacts do not prove the behavior. Do not implement a guessed contract as if it were original behavior.

## 2. Protocol has distinct request families

The native client exposes at least three related but distinct request families. Keep their credentials and endpoints separate.

| Request family | Proven operation | Role |
|---|---|---|
| Launcher credential | auth.asmx/CreateTicketSc3 | Sends launch credentials and a current service ticket to the authentication-side operation. |
| Per-service route | Conductor.asmx/Route | Sends a service ticket and receives the selected service server plus a service access token. |
| GameTransactions | service name GameTransactions.asmx; server app GamePlayServices | Runs game transaction requests using service-scoped Access Info and token selection. |

The native -rosHost option demonstrably affects RAGE cloud URL construction, but the current evidence does **not** prove it directly supplies the host stored in the GameTransactions Access Info records. Do not collapse these request families into one host/token configuration without further evidence.

## 3. Launcher credential request: CreateTicketSc3

### 3.1 Confirmed operation and fields

The launcher supplies GTAV_LAUNCH_EMAIL and GTAV_LAUNCH_TOKEN to the native engine. The engine consumes those environment variables in a separate asynchronous task, copies the values into a request-task object, queues it, and unsets the environment variables.

The dedicated operation component is the literal:

    auth.asmx/CreateTicketSc3

The recovered serializer emits at least these fields:

| Field | Recovered value/source |
|---|---|
| ticket | Current service-indexed ticket buffer; gated by the corresponding service-state flag. |
| platformName | Literal pcros. |
| nickname | Empty string in the observed serializer. |
| launchToken | Copied from the launcher-provided GTAV_LAUNCH_TOKEN. |
| fuzzyBuild | Build identity string when the loaded-module check permits it; otherwise empty. |
| email | Copied from the launcher-provided GTAV_LAUNCH_EMAIL. |

Both e161 and e173 show that CreateTicketSc3 uses the shared key/value form-field builder, not the RsonWriter path: serializer slot 26 calls the field helper six times in this order: ticket, platformName, nickname, launchToken, fuzzyBuild, email. The request setup config sets method selector 2 (POST) and enables the form Content-Type; the common setup helper adds Content-Type: application/x-www-form-urlencoded; charset=utf-8 when absent. The request is therefore POST with a form-urlencoded body. The field builder emits key=value pairs separated by ampersands (&) after the first field. Run #48 confirms that the HTTP task constructor used by this request initializes request-builder mode bit3, so these values are percent-encoded using the shared helper rules in §4.4.

### 3.2 Important credential distinction

The launchToken field and the per-service ticket field are distinct values with separate source paths. The launch token is copied directly from GTAV_LAUNCH_TOKEN. The per-service ticket is refreshed by the response to this same CreateTicketSc3 flow: the response parser reads Result.Ticket, the launch_credential_task completion callback passes the parsed result to a ticket-store helper, and that helper copies it into the service-indexed global ticket buffer. That same buffer is subsequently read by the CreateTicketSc3 request serializer and by Conductor.asmx/Route. This is a ticket refresh cycle; the initial seed value before the first successful response remains unknown. Do not substitute launchToken for ticket.

### 3.3 Still unknown

The complete base URL, any additional required headers, and full semantics of the nested response objects remain unresolved. Field order, ampersand/key-value separators, and percent-encoding are recovered. The HTTP verb, form Content-Type, request field names/order, core response parser contract, and ticket-buffer writer are also recovered below.


### 3.4 CreateTicketSc3 response parser contract

Both e161 and e173 parse a property tree under Result. The native parser is not evidence that the wire body is JSON; it only proves the client-side tree contract.

**Required fields recovered from the parser:**

| Result field | Expected value | Client handling |
|---|---|---|
| Ticket | non-null string, up to 511 characters | copied to the returned ticket structure and then to the service-indexed global ticket buffer. |
| SecsUntilExpiration | integer | required parse; converted from seconds to milliseconds in cached ticket metadata. |
| PlayerAccountId | integer | required parse; retained in the returned account/ticket record. |
| SessionKey | string field must exist; empty string is accepted | copied into the returned record (44-character storage slot). |

**Optional or nested fields observed:**

- Region: optional integer.
- Privileges: optional string.
- Privs: optional array; entries parse id (0–27), g (boolean/integer boolean), and ed (unsigned 64-bit value). Semantics of individual privilege IDs are not recovered.
- SslServices: optional string array, capped at 32 entries; entries are stored in a separate global list.
- DisabledSecurityFlags: optional integer.
- SessionId: optional 64-bit integer.
- SessionTicket: optional string, stored in a 127-character slot.
- CloudKey: optional string, stored in a 44-character slot.
- PublicIp: optional value parsed by a helper.
- PosixTime: optional unsigned 64-bit integer.
- IsSubAccount: optional value handled by a dedicated helper.
- RockstarAccount: optional nested object. When present, RockstarId is required as a 64-bit integer. Age, AvatarUrl, CountryCode, Email, LanguageCode, Nickname, and ZipCode are also read when present; other profile fields may exist beyond the inspected slice.
- Services: optional nested object with Count and Hosts. Each parsed Hosts entry contains ep (wildcard pattern, up to 255 characters) and h (host, up to 63 characters); the client caps the table at 32 entries.

**Ticket-store write path:**

- e161 launch_credential_task slot 4 (FUN_02d84f64) calls FUN_02d801a8 with the parsed response record.
- e173 launch_credential_task slot 4 (FUN_02da5d80) calls FUN_02da0fc4 with the parsed response record.
- Those helpers copy the ticket record into the e161 global buffer based at DAT_047950b8 and the e173 buffer based at DAT_047ca4b8. The Conductor owner later reads the ticket string from that per-service buffer.

**Server-supplied route table:** e173's response transformer copies Result.Services.Hosts into global table DAT_047ccfb8 (entry size 0x140) and stores the count in DAT_047e5218. The downstream per-service host selector iterates that same table, wildcard-matches the candidate against each entry's ep at offset +0x40, and uses the corresponding h field as the host. Therefore the Conductor Services.ep / Services.h match table is supplied by the CreateTicketSc3 response, not merely a hard-coded local default. The separate SslServices list is parsed into a different global list and must not be conflated with Services.Hosts.

This recovers the ticket renewal and Conductor host-map data flow, but it does not establish server-side business semantics or per-callsite value escaping.

### 3.5 Launch-credential HTTP task route identity and host selection

The e173 `launch_credential_http_request_task` host resolver (slot 13, `FUN_02da5574`; mirrored in e161) obtains a candidate identity through its virtual identity-builder slot. The shared builder (`FUN_02da4b50`) formats four values as `%s/%d/%s/%s`: the `rlTitleId` string-compatible base field, the 32-bit integer at `rlTitleId + 0x10`, the task service category, and an operation-path string from the child task's internal path buffer at `+0xe00`. This task reports category `launcherservices`.

The parent-to-child propagation mechanism is now partly recovered: e173 `launch_credential_task` slot 24 (`FUN_02da56c4`) calls the parent's virtual slot 12 (`vtable +0x60`), copies the returned NUL-terminated string (up to 0x7f bytes) into the child HTTP task's `+0xe00` buffer, and then invokes the child's URL/host selection path. The vtable slot-12 target is still unresolved in the current export (`0x032c18a8`, `<no_function>`). Separately, parent slot 25 (`FUN_02deeba8`) returns the literal `auth.asmx/CreateTicketSc3`; the direct relationship between that accessor and slot 12's returned string is not yet proven. Therefore the host resolver's final route component is confirmed as parent-supplied, but it is not yet proven that it always equals the slot-25 literal.

The host resolver wildcard-matches the assembled candidate against the server-supplied `Services.Hosts` table (`ep` pattern -> `h` host). On a match, it returns `h`. When no pattern matches, it uses the global host override at `DAT_047e5450` when non-empty; otherwise it falls back to `roscaelifer.thevakhovske.eu.org`. The shared URL compositor is now resolved in §6.5: it formats `<scheme><host>/<path>`, selecting `https://` when the low bit of its virtual `+0x58` callback is nonzero and `http://` otherwise. The semantic name/meaning of that callback remains unknown. This formatter does not itself append a port; whether the host callback's returned string includes one remains unresolved.


### 3.6 Nested CreateScAuthToken request in the launch-credential state machine

`CreateScAuthToken` is a distinct HTTP operation, but it is not an unrelated task that merely happens to share the same native payload. The e173 `launch_credential_task` completion callback (`FUN_02da5d80`, vtable slot 4) allocates a `create_ticket_http_task` child when the parent task's internal state field (`param_1[0x14]`) equals 2. The matching e161 callback (`FUN_02d84f64`) contains the same state-2 child-creation branch.

**Endpoint selection:** the child operation accessor returns `auth.asmx/CreateScAuthToken` when the engine selector is 1; otherwise it returns `socialclub.asmx/CreateScAuthToken` (e173 `FUN_02db4538`; e161 `FUN_02d9371c`).

**Request:** the child setup uses method selector 2 (POST) and enables the form Content-Type through the shared HTTP setup helper. The body fields are appended in this order:

| Field | Value/source |
|---|---|
| ticket | Parent-supplied ticket string when available; otherwise empty string. |
| audience | Literal `Game`. |
| ttlminutes | Decimal `43200` (constant `0xa8c0`). |
| userdata | Empty string. |

Both e161 and e173 use the shared key/value field builder. Run #48 confirms the child request is created with `rage::rlHttpTask::rlHttpTask(...)`, which invokes the same embedded builder constructor used by the Conductor task; that constructor sets mode bit3, and the subsequent reset preserves it. Therefore the four CreateScAuthToken values are percent-encoded with the shared helper rules in §4.4.

**URL assembly evidence (e173):** the nested child state machine resolves a host into `acStack_4f0`, obtains the operation path into `auStack_470`, then selects `https://` when its virtual scheme predicate returns true or `http://` otherwise. It formats the URL as `%s%s/%s` (scheme + host + slash + path) and passes that URL into the HTTP-base subobject at `this + 0x7c0` (`FUN_02da5d80`, artifact #48 `ros-access-info-vtable-functions.c` around lines 3812–3829). The exact predicate semantics and any later transport normalization are not fully recovered; do not hard-code a single scheme from this callsite alone.

**Response:** child vtable slot 19 (`FUN_02db455c` e173; `FUN_02d93740` e161) searches the parsed property list for top-level `Result`, requires a non-null string value, and copies that string to the parent task's `+0x956` buffer (capacity 0x100). This is a string result, not the CreateTicketSc3 `Result` object and not `Result.Ticket`.

**Parent follow-up:** when the launch-credential parent reaches state 3 with the required child status, it copies the parent email and the nested Result string into separate globals, checks the email for `@` and `.`, and then calls the ticket/account result helper. The callback eventually reports success/failure through its own task-state dispatch. The full server-side meaning of the nested Result string and the exact semantic relation between the two response objects remain unproven.

**Implementation rule:** keep `auth.asmx/CreateScAuthToken` / `socialclub.asmx/CreateScAuthToken` separate from `auth.asmx/CreateTicketSc3`. Do not place the CreateScAuthToken `Result` string into the service Ticket buffer or treat it as the CreateTicketSc3 `Result.Ticket`.

## 4. Conductor per-service route request

### 4.1 Route identity

The per-service task builds a four-component route identity using the format:

    %s/%d/%s/%s

The recovered components are:

1. A string-compatible base field from the rlTitleId object copied during rlInit.
2. The 32-bit integer at rlTitleId + 0x10.
3. Service category: launcherservices when task field +0xdf4 == 1, otherwise gameservices.
4. Operation path: Conductor.asmx/Route.

The exact business meaning of the first two identity components is not yet established. Preserve them as separate fields in any implementation; do not rename them to guessed product/title semantics.

### 4.2 Host selection

The per-service host selector performs a wildcard match of the candidate identity against the Services.ep pattern table. When a pattern matches, it returns the corresponding Services.h host entry. The e173 dataflow is direct: CreateTicketSc3 response Result.Services.Hosts is parsed into records containing ep and h, copied to global DAT_047ccfb8 with count DAT_047e5218, then consumed by the per-service selector. The equivalent route-table behavior is present in the e161 payload as well.

When no pattern matches, the per-service route builds this fallback host pattern:

    conductor-<domain>.ros.rockstargames.com

This is distinct from the manager-level Access Info host selector. The manager-level path uses the rosHost option when nonempty, otherwise the literal fallback roscaelifer.thevakhovske.eu.org (and may combine it with a manager prefix). Do not use the manager fallback as the per-service Conductor fallback.

### 4.3 HTTP method, Content-Type and body

Both e161 and e173 per-service task-owner bodies prove the following:

- HTTP method selector is 2; the recovered method table maps 2 = POST.
- The request config enables the form content type. The generic setup helper adds this header when it is not already present:

    Content-Type: application/x-www-form-urlencoded; charset=utf-8

- The owner explicitly appends a body field named ticket.
- The ticket value is taken from the per-service ticket buffer at index-scaled offset index * 0xf00, gated by the matching per-service availability flag.

The field helper constructs a key/value pair (key, =, value) and tracks the field count. This proves that ticket is a form-style field in the request builder. It does **not** yet prove that ticket is the only body field that can be appended later in the complete request pipeline.

### 4.4 Form value encoding confirmed

The shared request-builder value helper has conditional behavior:

- If request-builder mode bit3 is set: spaces become `+`; ASCII letters, digits, `.`, `_`, `~`, and `-` pass unchanged; other bytes are percent-escaped as `%hh` using lowercase hexadecimal.
- If bit3 is clear: the value is appended raw.

**Run #48 proves bit3 is set for the Launcher V2 form-request paths traced here.** The embedded builder constructor is identical in both payloads:

- e173 `FUN_02d1c338` writes `*(byte *)(param_1 + 0xd4) = *(byte *)(param_1 + 0xd4) & 0xf0 | 8` at pseudocode line 6001. Since `param_1` is a qword pointer, this is builder offset `+0x6a0`, i.e. HTTP-task offset `+0x740` (embedded builder begins at task `+0xa0`).
- e161 `FUN_02cfb51c` performs the same write at line 6005.

The corresponding `rage::rlHttpTask::rlHttpTask` constructors (`FUN_02d999b0` e173; `FUN_02d78b94` e161) call those builder constructors, then call reset helpers (`FUN_02d1c704` / `FUN_02cfb8e8`). Those reset helpers clear bit2 (`& 0xfb`) and later bits1+2 (`& 0xf9`), but preserve bit3. The constructors finally set bit0 only; this does not disable encoding.

**Call-path checks in Run #48:**

- CreateTicketSc3 HTTP task: e173 `launch_credential_task` slot24 `FUN_02da56c4` allocates the HTTP child and calls `rage::rlHttpTask::rlHttpTask` (lines 4203–4207); e161 slot24 `FUN_02d848a8` has the matching constructor call (lines 4203–4207 in the e161 export). The six-field serializer then uses the task's embedded builder at `+0xa0`.
- CreateScAuthToken HTTP task: e173 `launch_credential_task` slot4 `FUN_02da5d80` allocates the `create_ticket_http_task` child and calls the same `rage::rlHttpTask::rlHttpTask` (lines 3514–3517); e161 slot4 `FUN_02d84f64` has the mirrored call (lines 3514–3517). The four-field serializer appends to that task's embedded builder at `+0xa0`.
- Conductor per-service task: both per-service task owners also allocate and initialize through the same `rage::rlHttpTask::rlHttpTask` constructors before appending the `ticket` field to the embedded builder.

Therefore the known form-urlencoded fields in **CreateTicketSc3, CreateScAuthToken, and Conductor Route** use the percent-encoding branch; they are not raw-appended. The `&` separator and `key=value` layout are also confirmed. Do not generalize this form-builder rule to GameTransactions `RsonWriter` payloads.

## 5. Conductor response contract

The native response handler traverses a parsed property tree. Do not label the wire format JSON without a wire capture or additional serialization evidence.

### 5.1 Route success

For a Route branch, the handler reads assignedServer and then these members:

| Member | Parsed type | Access Info record destination |
|---|---|---|
| assignedServer.url | string | record base, bounded to 0x7f bytes |
| assignedServer.id | integer | +0x80 |
| assignedServer.port | integer | +0x84 |
| serviceAccessToken | string | +0x88, bounded to 0x800 bytes |

Success requires a non-empty URL/host and non-empty service token. The client stores these values in its service-indexed Access Info record.

### 5.2 Delay alternatives

The same handler recognizes a Delay branch with reason and integer delaySeconds:

| Delay.reason | Native result |
|---|---|
| NO_SERVER_AVAILABLE | result 2 |
| GEO_MOVE | result 1; stores delaySeconds through task state |
| NO_SERVERS_INGRESS | result 3 |
| malformed or unrecognized data | failure result -1 |

These are client parser outcomes, not a complete server-side retry policy. The exact timing/retry orchestration still needs to be recovered.

### 5.3 Additional parsed response metadata

The parser also examines top-level metadata keys Status, Error, Code, CodeEx, Context, Location, and Msg. The full semantic schema and exact wire envelope are not yet established.

## 6. GameTransactions request routing and authentication

### 6.1 Host selection and service index

The base transaction task reports service name GameTransactions.asmx and server application GamePlayServices.

GameTransactionBaseHttpTask::GetUrlHostName reads a task-local integer service index from this + 0x7c0, selects the matching Access Info record, and returns its host only when the stored index and record validity/state checks pass.

Run #45 directly resolved the Configure path for the four transaction classes that were traced:

| Transaction class | Successful Configure service index |
|---|---:|
| HeartBeatGameTransactionHttpTask | 0 |
| GetCatalogGameTransactionHttpTask | 0 |
| SessionRestartGameTransactionHttpTask | 0 |
| GetBalanceGameTransactionHttpTask | 0 |

Both e161 and e173 agree. The base Configure rejects a nonzero first argument; on success it writes 0 to this + 0x7c0 and copies its second argument to this + 0x7c4. For HeartBeat, SessionRestart and GetBalance, the first argument is derived from manager state +0x10; successful Configure therefore requires that manager field to be zero. This is the complete mapping for these four recovered transaction classes, not for every possible ROS service.

### 6.2 Authorization header selection

The native ApplyServiceTokenHeader helper uses a task virtual predicate (UsesGSToken) to choose one of two schemes:

- If false, it looks up the service-scoped Access Info token at record offset +0x88 and builds:

    Authorization: RSACCESS token=<serviceAccessToken>

- If true, it uses the session-manager token at manager offset +0xc0 and builds:

    Authorization: GSTOKEN token=<session-manager-token>

The client checks that the relevant Access Info state is ready (state value 3) and that required host/token fields are non-empty. `ApplyServiceTokenHeader` calls a task virtual predicate at vtable byte offset `+0x110`; its boolean result selects the two schemes above. The predicate cell is read relative to the concrete task's **primary vtable address point**. Run #50's earlier secondary-address-point extraction is invalid for token policy; the corrected Run #53 primary-address-point results and per-task boolean returns are listed below. Do not assume every transaction uses the same Authorization scheme.

### 6.3 HTTP method selector

The native method table maps:

| Selector | HTTP method |
|---:|---|
| 0 | INVALID |
| 1 | GET |
| 2 | POST |
| 3 | PUT |
| 4 | DELETE |
| 5 | HEAD |
| 6–7 | Unknown/unreadable; do not assign meanings |

The method selector is stored at request-builder field +0x4fc, distinct from the transaction service index at task +0x7c0. Run #52 resolves the selector path end-to-end. `GameTransactionBaseHttpTask::Configure` calls a virtual at `this` vtable offset `+0xa8` and stores its return in config field `+0x2c`; e161 `FUN_02d795c4` / e173 `FUN_02d9a3e0` pass that selector to setters e161 `FUN_02cfbdb0` / e173 `FUN_02d1cbcc`, which write it to request-builder `+0x4fc`. Concrete task owners explicitly set the primary vptr at object offset 0 and pass that same object pointer into `Configure`, allowing the `+0xa8` slot to be resolved against each task's primary address point. In both e161/e173, HeartBeat, SessionRestart and GetBalance resolve this slot to `GameTransactionBaseHttpTask::GetHttpVerb()` (returns 2 = POST); GetCatalog resolves it to `GASPrototype<GASStringObject,GASEnvironment>::IsBuiltinPrototype()` (returns 1 = GET). Thus the recovered manager task methods are POST for HeartBeat, SessionRestart and GetBalance, and GET for GetCatalog. The latter's target retains its Ghidra symbol name; its observed return value is what supplies selector 1 on this Configure path. Run #52 also decompiled base `Serialize` (e161 `0x027b30b0`, e173 `0x027d11c8`), which only writes `GameVersion` through `RsonWriter` and is unrelated to method setup.

**Run #53 HTTP method and token dispatch confirmation:** the concrete task owner writes its primary vptr at object offset 0. In that same primary vtable, `ApplyServiceTokenHeader` is at `+0xe8`; its body calls the policy virtual at `this` vtable `+0x110`. The independently inspected e161/e173 targets return constants: `IsBuiltinPrototype` returns 1, while `GFxASCharacter::GetMember` returns 0. `ApplyServiceTokenHeader` tests the low bit: 1 selects `Authorization: GSTOKEN token=` from session-manager `+0xc0`; 0 selects `Authorization: RSACCESS token=` from service Access Info `+0x88`.

| Transaction task | e161 primary AP | e161 `+0x110` target / return | e173 primary AP | e173 `+0x110` target / return | Normal Authorization scheme |
|---|---:|---|---:|---|---|
| HeartBeat | `0x03276ff0` | `IsBuiltinPrototype` / 1 | `0x03299148` | `IsBuiltinPrototype` / 1 | GSTOKEN |
| GetCatalog | `0x03277348` | `GFxASCharacter::GetMember` / 0 | `0x032994a0` | `GFxASCharacter::GetMember` / 0 | RSACCESS |
| SessionRestart | `0x032774a8` | `GFxASCharacter::GetMember` / 0 | `0x03299600` | `GFxASCharacter::GetMember` / 0 | RSACCESS |
| GetBalance | `0x03277608` | `IsBuiltinPrototype` / 1 | `0x03299760` | `IsBuiltinPrototype` / 1 | GSTOKEN |

The predicate cell addresses, in the same task order, are e161 `03277100`, `03277458`, `032775b8`, `03277718`; e173 `03299258`, `032995b0`, `03299710`, `03299870`. These are measured from each task owner's primary address point written at object offset 0, not the earlier `GetUrlHostName`-relative table cells. Both `ApplyServiceTokenHeader` implementations also have an early guard (`DAT_03eeb050` in e161; `DAT_03f16720` in e173): when nonzero they return success before evaluating the predicate or appending either Authorization scheme. The runtime meaning of these guard globals is not yet recovered; the table above describes the normal, non-early-return path.

**V4 cross-build validation (launcher.V4.apk):** An independent resolver reads the Itanium _ZTV symbols and AArch64 RELA relocations directly from V4 libgtav.so, avoiding a second full Ghidra import. The V4 task objects use the same relevant primary-vtable offsets: +0xa8 (GetHttpVerb), +0xe8 (ApplyServiceTokenHeader), and +0x110 (UsesGSToken). The resolver found all 6 concrete task vtables, resolved 7,890 relocation-backed pointer slots, identified 7 policy/verb method symbols, and validated all six expected return pairs.

| V4 task | Primary address point | UsesGSToken return | Authorization | GetHttpVerb return | Method |
|---|---:|---:|---|---:|---|
| HeartBeat | 0x03199148 | 1 | GSTOKEN | 2 | POST |
| GetCatalog | 0x031994a0 | 0 | RSACCESS | 1 | GET |
| GetBalance | 0x03199760 | 1 | GSTOKEN | 2 | POST |
| SessionRestart | 0x03199600 | 0 | RSACCESS | 2 | POST |
| SessionStart | 0x03198000 | 0 | RSACCESS | 2 | POST |
| GetCatalogVersion | 0x03199358 | 0 | RSACCESS | 2 | POST |

The first four task policies and verbs independently match the V2 e161/e173 Run #53 matrix above. SessionStart and GetCatalogVersion are additional V4 task classes; this does not prove the same classes or policy exist in V2. The V4 symbol table shows identical-code-folded aliases: for example, HeartBeat and GetBalance share the same UsesGSToken implementation address, while GetCatalogVersion / GetCatalog / SessionRestart / SessionStart share the zero-return implementation. The resolver deliberately records method-specific aliases and checks returned constants, rather than inferring behavior from the symbol name alone.

Evidence: V4 APK Run #32 (50786630732), APK SHA-256 cd706a6599a3acfc5794439afdf5b6c17db0c7da176f5214a870aab5cf5a8a95; V4 libgtav.so SHA-256 d033400197c52d7baeafadea0097baca63786a44cd313a0068d7fda54b9ef5bf. Fast ELF resolver commit 63f03a8, Run #3 (50838885563), artifact 17452539741. This is static cross-build validation, not runtime packet capture or proof of byte-for-byte wire compatibility.

**V4 TLS-context cross-build evidence (fast ELF resolver, no second Ghidra import):** all six concrete GameTransaction primary vtables resolve exactly one GetSslCtx entry at `+0x60`, targeting `GameTransactionBaseHttpTask::GetSslCtx` at ELF VA `0x026d4954` (12 bytes). Its bytes are `e8ff00b000dd43f9c0035fd6`, decoded as `ADRP X8; LDR X0, [X8, #0x7b8]; RET`. This loads the pointer stored in the global `s_RosSslCtx` at ELF VA `0x046d17b8`; the global is in the zero-fill memory region and its runtime value is not present in the file image. Therefore the shared SSL-context storage is identified, but the actual initialized SSL object/configuration is not.

The base `GameTransactionBaseHttpTask::UseHttps()` body at `0x00723a18` is an 8-byte constant-return function returning `1` (true). The exact UseHttps vtable byte offset is deliberately left unresolved: identical-code folding makes this same address appear under many unrelated one-return methods and several slots, so pointer matching alone cannot prove the virtual index. Do not treat the candidate offsets in the analysis artifact as a confirmed slot.

Artifact: V4 task-vtable Run #8 `50840862814`, artifact `17455177675`; source `libgtav.so` SHA-256 remains `d033400197c52d7baeafadea0097baca63786a44cd313a0068d7fda54b9ef5bf`. Tests #515–#517 passed. This gives static HTTPS/SSL-context selection evidence only; later direct-call and caller-body comparisons in Runs #16–#20 below recover the TLS handshake and hostname/certificate-processing paths. Exact TLS version negotiation, trust-anchor source, full CA policy, callback retry/close semantics and runtime SSL-context contents remain unresolved. The absence of a dynamic libssl/wolfSSL dependency does not prove TLS is absent.

**V4 SSL-context initialization chain (Run #10, direct AArch64 ELF evidence):** the only store reference to `s_RosSslCtx` found in V4 `libgtav.so` is in `rage::rlInit` (`0x02c648e0`). The call immediately before the store at `0x02c64ac0` is `BL 0x02c42d5c` → `rage::netTcp::GetInsecureSslCtx()` (symbol size 324); the earlier call at `0x02c64aa0` is `BL 0x02d9dd94` → `wolfSSL_Init()` (symbol size 308). The returned X0 from `GetInsecureSslCtx` is then stored into `s_RosSslCtx` at `0x046d17b8`. The ELF scanner found 103 references to this global and exactly one store site; other observed references are loads. Thus V4 contains a direct `wolfSSL_Init` call and a named insecure-context factory in the same `libgtav.so`; this does **not** yet prove the factory's verification mode or certificate policy from its name. Evidence: Run #10 `50842267144`, artifact `17453849836`, source SHA-256 `d033400197c52d7baeafadea0097baca63786a44cd313a0068d7fda54b9ef5bf`. Run #13 subsequently recovered both factory bodies and their mode-field writes; Runs #18–#20 then mapped the shared TLS consumers and direct caller paths. The precise meaning of the mode bits and their effect on trust/verification policy remain unresolved.

**V2 e173 ↔ V4 SSL storage and initializer cross-check (Run #12):** using the pointer returned by `GameTransactionBaseHttpTask::GetSslCtx` (rather than relying on optional local symbol names), both builds resolve the shared storage address to `0x046d17b8`. Scanning that exact address finds 103 code references and exactly one store in each build. Both `rlInit` bodies have direct `BL` instructions at the same sites and targets: `0x02c64aa0 → 0x02d9dd94` (V4 symbol `wolfSSL_Init`), `0x02c64abc → 0x02c42d5c` (V4 symbol `GetInsecureSslCtx`), and `0x02c64ae4 → 0x02c42c18` (V4 symbol `GetSecureSslCtx`). V2's symbol table does not name those targets, so the labels are borrowed from the V4 symbol table; the V2 evidence is the actual call instructions and matching addresses. The V2/V4 `GetSslCtx` 12-byte body hash matches exactly (`8bd4d6237af8600f9457a8ffbf53f66c28b8fb5d663f86ea1e74ce0d43ee79c5`).

The common `rlInit` control flow first requires the `wolfSSL_Init` return value to equal 1. It then selects one of the two context factories: when the pointer loaded from global `0x046e53d8` is nonzero, it calls `GetInsecureSslCtx`; otherwise it reads the pointer at `0x046e5450`, and a null pointer or a zero first byte also branches to `GetInsecureSslCtx`. Only when that second pointer exists and its first byte is nonzero does the code call `GetSecureSslCtx`. Either factory's returned pointer is stored in the shared context global at `0x046d17b8`, followed by a null check. The two config globals are not yet mapped to named Java/settings semantics, so this records control flow only—not the user-visible meaning or certificate-validation result.

Evidence: corrected V2/V4 comparison Run #12 `50843848540`, artifact `17455769287`; V2 e173 SHA-256 `84aba54f079ea7bc8d1412a2df488c09f92572ae052da96df099936ef2afb1f6`; V4 libgtav SHA-256 `d033400197c52d7baeafadea0097baca63786a44cd313a0068d7fda54b9ef5bf`. Run #13 `50844576741`, artifact `17456681864`, subsequently confirmed the six factory/initializer bodies and hashes below are byte-identical between the two builds.

**V2/V4 factory-body comparison (Run #13):** the following executable bodies are byte-for-byte identical at their shared ELF virtual addresses, despite V2 lacking local symbol names for several functions:

| Function | ELF VA | Bytes | SHA-256 (both builds) |
|---|---:|---:|---|
| `GetSecureSslCtx` | `0x02c42c18` | 324 | `4d0ad91eb8f9b11ddfcae1bf0ab89e2b6e2c68c0b1cda65f31f11428e29765d5` |
| `GetInsecureSslCtx` | `0x02c42d5c` | 324 | `879f3238f131a92f292b70dec990dafadada18ef027144138b0e6bbd0a9c2bcb` |
| `rlInit` | `0x02c648e0` | 2,672 | `4c571840129491bac2a784cde5050e91d4d123696072ab2d62335bbcc8fb5331` |
| `GetSslCtx` | `0x026d4954` | 12 | `8bd4d6237af8600f9457a8ffbf53f66c28b8fb5d663f86ea1e74ce0d43ee79c5` |
| `wolfSSL_CTX_new_ex` | `0x02d9dc88` | 268 | `899781e486926508e10d67424b8bfb4dc70bda2b494ca23960df75fd91f8d6de` |
| `wolfSSL_Init` | `0x02d9dd94` | 308 | `c655df111ba426ac38be63f49bc0cc182c883433e62035336b78904efae3f0a9` |

The secure and insecure factories each call the same `wolfSSL_Init` and `wolfSSL_CTX_new_ex` implementations. Their 324-byte bodies are identical across V2 and V4, but the secure and insecure variants differ at two mode inputs. Before `wolfSSL_CTX_new_ex`, `GetSecureSslCtx` writes option word `0x00010303` while `GetInsecureSslCtx` writes `0x01010303`. After context creation, both set bit 1 at context byte offset `+0x9b` and clear the low four bits of the 16-bit field at `+0x99`; then `GetSecureSslCtx` ORs `1` into that field while `GetInsecureSslCtx` ORs `2`. These are proven internal mode differences; Runs #18–#20 below map important consumers of the fields and confirm peer-certificate/hostname routines, but do not decode the exact policy meaning of each bit. Do not equate the label `Insecure` or mode value `2` with a disabled certificate check.

Evidence: V2/V4 body comparison Run #13 `50844576741`, artifact `17456681864`; all six hashes above match exactly. The comparison uses V4 ELF symbol sizes/labels to inspect corresponding V2 bytes at the same file-backed addresses; symbol-name absence in V2 is not treated as code absence.

**V2/V4 HTTP-to-TLS bridge and verification call graph (Runs #16, #18–#20):** the native HTTP path is not just linked to an SSL global. `GameTransactionBaseHttpTask::Configure` obtains the context through `GetSslCtx`/vtable slot `+0x60`; `rlHttpTask::Configure` stages the pointer into its request state; `netHttpRequest::Init` accepts a `WOLFSSL_CTX*`; and `netHttpRequest::Connect` uses that context while entering the async `netTcp` path. The same seven function bodies below are byte-identical in V2 e173 and V4 `libgtav.so`:

| HTTP/SSL bridge function | ELF VA | Bytes | SHA-256 (both builds) |
|---|---:|---:|---|
| `GameTransactionBaseHttpTask::Configure` | `0x026d10a0` | 296 | `362e8da555dbcff937886a02ebf399679311fe2d9dd73ed9bc33c115d8d98d2d` |
| `rage::rlHttpTask::Configure` | `0x02c9a3e0` | 540 | `6ee89e0adba2a11449f8638cac04a9ceedf33e5cd951d87be6fcde8ba1e02a5e` |
| `fiCloudHandle::Get` (namespace/service overload) | `0x02cc8340` | 1,652 | `07430c434283c651fcd20b4065ce7c8ae99da2ea5c4ade296d09f96d91f453c2` |
| `fiCloudHandle::Get` (path overload) | `0x02cc89c4` | 1,244 | `eede34fb71c2d8193bcfaf9f2c1466c8498d8b6c365ba453079232a2deece6ff` |
| `fiCloudHandle::Post` | `0x02cc8ea0` | 1,332 | `1e5420b32c56e652804c79290fb596bc93736b47d74181c2bdadb1c2fe5fef09` |
| `netHttpRequest::Init` | `0x02c1ca08` | 176 | `85f7e0e0ec2394bcdc1af063658d8b6e8207a62baa20f85736f398e3194e5445` |
| `netHttpRequest::Connect` | `0x02c1fc08` | 984 | `09bcef844a5ab79cdda04c844c18419ae9b303a42274a6c4123f40673c2ad534` |

`fiCloudHandle::Post` passes `s_RosSslCtx` directly to `netHttpRequest::Init`. `netHttpRequest::Init` stores the `WOLFSSL_CTX*` in request state at offset `+0x698`; `Connect` reads that state, installs the SSL I/O callback at the SSL context/session callback slot `+0xb8`, and continues through `netTcp::ConnectFd`, socket-info allocation and queued async operations. In the update path, the request advances through DNS resolution, connect, HTTP header send and response handling. This confirms the native GameTransaction HTTP layer uses the same TLS-capable transport path. It does not provide a packet capture or prove the final serialized request bytes.

The next seven TLS/certificate core bodies also match byte-for-byte at the same VAs/sizes in both builds:

| TLS/certificate function | ELF VA | Bytes | SHA-256 (both builds) |
|---|---:|---:|---|
| `DoVerifyCallback` | `0x02da76e8` | 432 | `d33b5e498ef6939a13b039130e9a05466ef972cf8b7935abd076b2a5e779e69a` |
| `InitSSL` | `0x02da224c` | 1,804 | `bbfdda02c562f56d6ff00d02db00f9c87e114f7dc2adffd6cbbe43b9baea191d` |
| `InitSSL_Ctx` | `0x02da10b8` | 380 | `273e431a92e943cdd0dbb64ec6f0f11fbbc3c1fac735bb3211aebdc51496e569` |
| `InitSSL_Suites` | `0x02da1f1c` | 264 | `eed73f998e77573a361ac1962fc61753520ed9734bef97e25027f63ca1fbf669` |
| `ProcessBuffer` | `0x02d9f0c0` | 5,420 | `1bdbf226e8cef891f9169c807f1bc65ac66e9c359780a01ebb394676d64b4f6c` |
| `ProcessPeerCerts` | `0x02da7898` | 3,572 | `e035f501b6acf4a739f3e2d8a6626aadb50454477aa4f4d1bdda4b308969b2d2` |
| `wolfSSL_check_domain_name` | `0x02da0de4` | 260 | `856f6fba1b4637385ff6eb60d55c698e7bbc97eb8e8c32567efd57199fd2f9d2` |

The caller bodies that connect these routines to the transport are also byte-identical in V2/V4:

| Caller | ELF VA | Bytes | SHA-256 (both builds) |
|---|---:|---:|---|
| `DoHandShakeMsgType` | `0x02db3668` | 2,532 | `971ae7ae37e0b98e3db0dffbeba326d77796a8866483cdedd4c785d7932b4d6b` |
| `HandleTlsResumption` | `0x02db280c` | 432 | `9b58f734acc7614337411baffe20032f098cbb7d240a687fdf59f6a820096efa` |
| `ReceiveData` | `0x02dade80` | 624 | `fae7e14d6ef5e053d4475a8dcf0aa4da8d9434be722e0c60ec847e2db29aca5f` |
| `SendData` | `0x02dadb50` | 816 | `f501268f2cc579341d5dbb4c4bdad25d89d29e2b25c5dc76672f479521c565fa` |
| `rage::netTcp::WorkerUpdate` | `0x02c42ea0` | 3,940 | `75a4e88dcaf51602ade313315321265a4b8cbc5e3857ecac6294dd1b2780d5ba` |
| `rage::netRelay::GetCreateEndpoint` | `0x02c3e564` | 1,460 | `9d05c5eb76204651614bb8a9167234441f3f30d3006558b7346e46e14aaaa899` |
| `rage::netRelay::Update` | `0x02c30adc` | 12,312 | `1140420ed582913ca7145fb98b742cc5bad685cc76d4ebece4b781c9aaff6aa5` |
| `rage::netRelay::SendData` | `0x02c3ed40` | 484 | `da1fc6cd48a4a2724ad36efa9da3cb21b5dafe8c6b176bf0dae1b3a849ca34e9` |

**Static certificate/hostname path:** V4 `rage::netRelay::GetCreateEndpoint` creates an SSL session with `InitSSL`, formats an endpoint-derived name into a stack buffer, then calls `wolfSSL_check_domain_name(ssl, buffer)` directly at `0x02c3ea00`. The formatter is called at `0x02c3e9f4` with the `netSocketAddress` argument and two read-only pointer arguments; the literal contents/format are not yet recovered, so the buffer is described only as an endpoint-derived name. In `rage::netTcp::WorkerUpdate`, code loads the SSL session from `[x26]` and an optional name pointer from `[x27 + 0x38]`; if the name pointer is non-null it calls `wolfSSL_check_domain_name` at `0x02c438ec`, and only on a successful return proceeds to `wolfSSL_connect` at `0x02c438f8`. This is a direct pre-handshake hostname-check setup, not merely an unused API symbol.

The raw AArch64 direct-call scan additionally found four `wolfSSL_connect` callsites (in `netRelay::Update`, `netTcp::WorkerUpdate`, `SendData` and `ReceiveData`) and two `wolfSSL_accept` callsites (in `SendData` and `ReceiveData`). `DoHandShakeMsgType` calls `ProcessPeerCerts`; `ProcessPeerCerts` calls `DoVerifyCallback` twice, while `ProcessBuffer` calls it once. `InitSSL_Ctx` calls `wolfSSL_CertManagerNew_ex`; `ProcessPeerCerts` also calls `ParseCertRelative` and `AddCA` on its certificate-processing path. These routines establish that peer-certificate parsing and custom callback/CA processing are present in the native stack.

wolfSSL's documented API contract states that `wolfSSL_check_domain_name` called before `wolfSSL_connect`/`wolfSSL_accept` adds a domain-name check against the peer certificate; its documented default checks include certificate date range and signature verification. See the [wolfSSL Setup API](https://www.wolfssl.com/documentation/manuals/wolfssl/group__Setup.html) and [Keys and Certificates manual](https://www.wolfssl.com/documentation/manuals/wolfssl/chapter07.html). The static callsites above align with that contract. However, the application also selects between the two internal context factories and contains custom peer-certificate/callback code, so the exact trust-anchor source, CA policy, mode-bit semantics and any custom bypass behavior remain unresolved. The absence of direct calls to exported symbol names such as `wolfSSL_CTX_set_verify` or `wolfSSL_CTX_load_verify_locations` is not evidence that verification is disabled: this build has a custom certificate-manager/peer-cert path, and indirect calls are not covered by the raw direct-`BL` scan.

**Evidence and limitations:** HTTP bridge comparison Run #16 (`50848971345`), artifact `17458965848`; TLS core comparison Run #18 (`50851236769`), artifact `17458034079`; direct-call xrefs Run #19 (`50888764908`), artifact `17475759021`; caller-body comparison Run #20 (`50890606381`), artifact `17477575299`. V2 e173 SHA-256 `84aba54f079ea7bc8d1412a2df488c09f92572ae052da96df099936ef2afb1f6`; V4 `libgtav.so` SHA-256 `d033400197c52d7baeafadea0097baca63786a44cd313a0068d7fda54b9ef5bf`. V2 lacks several local symbol names; for those functions the labels and VA/size were borrowed from V4, while the V2 bytes and BL instructions were independently read from the V2 ELF. The direct-call scanner covers executable segments and `BL imm26` only; it does not resolve indirect calls, function-pointer dispatch or tail calls. No runtime execution or packet capture was performed, so TLS negotiation outcome, runtime trust configuration and byte-exact wire behavior remain unverified.

**Run #53 Content-Type setup path:** `GameTransactionBaseHttpTask::Configure` calls a virtual at task vtable `+0x98` and stores its return in local config field `+0x20` (`param_2[4]` for the common setup helper). e161 `FUN_02d795c4` / e173 `FUN_02d9a3e0` pass a non-null/non-empty value into `rage::atStringBuilder::AppendOrFail` at task `+0x128`, which is offset `+0x88` inside the request-config subobject at task `+0xa0`; the append is subject to the request-state check `*(int *)(task + 0x65c) - 1 < 6`. For HeartBeat, SessionRestart and GetBalance, primary vtable `+0x98` resolves to `GameTransactionBaseHttpTask::ContentType()` (e161 `0x027b2dcc`, e173 `0x027d0ee4`), returning the raw line `Content-Type: application/text\r\n`. For GetCatalog, primary `+0x98` resolves to `GFxASCharacter::GetRelativeTarget()` (e161 `0x0081d7f0`, e173 `0x00823a10`), whose body returns 0, so this line is not staged by this path. `Configure` initializes local setup flag byte `+0x28` (`param_2[5]`) to 0; therefore the helper's alternate form-urlencoded Content-Type insertion branch is not selected. The same request-config subobject at task `+0xa0` is used by `ApplyServiceTokenHeader` to pass the name `Authorization`, its constructed value, and length to e161 `FUN_02cfca04` / e173 `FUN_02d1d820`; this ties the Content-Type string buffer to the request-header configuration object, rather than an unrelated builder. The Configure form-urlencoded branch has a separate short-circuit fallback: when local flag byte `param_2[5]` is `1`, it first calls e161 `FUN_02cfc5ec` / e173 `FUN_02d1d408` with the same request-config subobject and header name `Content-Type`; only if that call reports failure does it call e161 `FUN_02cfc6b8` / e173 `FUN_02d1d4d4` with value `application/x-www-form-urlencoded; charset=utf-8`. Since Configure initializes the flag to 0 on the normal GameTransactions path, neither helper is called there. Run #54 decompiled the Content-Type/Authorization helper bodies and established their request-config buffer behavior as described below; final transport serialization and exact bytes ultimately sent on the wire remain unproven. Do not generalize Conductor's form-urlencoded Content-Type to GameTransactions.


### 6.4 Recovered transaction request construction (internal serializer layer)

Run #45 artifact `17252381225` exposes the manager-side callers in both e161 and e173. Run #49 artifact `17256975331` adds the base/transaction endpoint accessors and response handlers. Run #51 artifact `17258747362` decompiles the concrete `GameTransactionItems::Serialize` and `SessionStartTransaction::Serialize` bodies in both payloads. Run #52 artifact `17259653910` adds both base `Serialize` bodies and decodes the SessionStart flag literal. The serializer property names and high-level structure are now partly recovered, but **complete wire bytes, the full concrete URL, and complete response schemas** remain unresolved.

| Transaction task | Manager caller | Native object serialized into `RsonWriter` | `GetServiceEndpoint` (e173 / e161) | Returned endpoint component (Run #49) | What is confirmed |
|---|---|---|---|---|---|
| HeartBeatGameTransactionHttpTask | `GameTransactionSessionMgr::SendHeartBeat` | `NetworkGameTransactions::GameTransactionItems` | `0x027d4a04` / `0x027b68ec` | `UpdateData` | Calls `GameTransactionItems::Serialize`, then passes the writer to the task's Configure path. The manager applies a heartbeat interval/state gate before creating the task. |
| SessionRestartGameTransactionHttpTask | `GameTransactionSessionMgr::TriggerSessionRefresh` | `SessionStartTransaction` | `0x027d5044` / `0x027b6f2c` | `SessionRestart` | Calls `SessionStartTransaction::Serialize`, then passes the writer to `GameTransactionBaseHttpTask::Configure`; associated manager response/state pointers are attached to the task. |
| GetBalanceGameTransactionHttpTask | `GameTransactionSessionMgr::TriggerGetBalance(bool,bool)` | `SessionStartTransaction` | `0x027d50ec` / `0x027b6fd4` | `GetBalance` | Also calls `SessionStartTransaction::Serialize`; the two boolean arguments are copied into two one-byte fields of the transaction object before serialization. |
| GetCatalogGameTransactionHttpTask | manager owner `FUN_027c4b78` (e173) / `FUN_027a6bbc` (e161) | Empty/zero-initialized `RsonWriter` state supplied to Configure | `0x027d4ef4` / `0x027b6ddc` | `GetCatalog` | The task is configured without a separately recovered populated transaction object in this owner. Do not infer that the final request has no body until the common serializer path is fully traced. |

The base Configure path in both engines rejects a nonzero first argument, writes service index `0` to task `+0x7c0`, copies its second argument to `+0x7c4`, invokes the task's request configuration path, and applies the supplied RsonWriter data when the task's serializer flags require it. The HeartBeat caller, SessionRestart caller and GetBalance caller all derive that first argument from manager state `+0x10`; successful configuration therefore requires that value to be zero.

**Run #49 / #53 endpoint and path evidence:** e173 and e161 `GameTransactionBaseHttpTask::GetServicePath` format five ordered components using `"%s/%d/%s/%s/%s"`. Run #53 decompiled the body and resolves the data sources: component 1 is the NUL-terminated C-string at the engine config pointer (`DAT_047afdc0` e161 / `DAT_047e51c0` e173), which is populated by `rage::rlInit(sysMemAllocator*, netSocket*, rlTitleId*, unsigned int)` from its `rlTitleId*` argument (copied as `0x250` bytes); component 2 is a 32-bit value read from that same config object at `+0x10` (its semantic name/value are not recovered); components 3–5 are virtual results at task vtable offsets `+0x90`, `+0xa0`, and `+0x88`, respectively. The base metadata accessors return `GamePlayServices` (component 3) and `GameTransactions.asmx` (component 4). The concrete endpoint accessors return `UpdateData` (HeartBeat), `GetCatalog`, `SessionRestart`, and `GetBalance` (component 5). A separate `SessionStartGameTransactionHttpTask` accessor also returns `SessionStart`, but it is not one of the four manager-owner task types listed above. The actual first config string and numeric `+0x10` value remain unknown; this format is a path template, not a complete URL or proof of scheme/host.

**Run #51 serializer bodies (e161/e173):**

- `NetworkGameTransactions::GameTransactionItems::Serialize` emits `catalogVersion` when the session/global catalog state and a virtual readiness check permit it. When the session-manager state equals 8 and the nonce pointer is non-null, it emits `TransactionNonce`. It then emits integer `slot` and an `items` container. Each item record is 12 bytes and is serialized with integer-like fields `itemId`, `value`, and `price`. The writer chooses an array/object delimiter from its current container mode; this must be preserved rather than assuming JSON syntax from the RsonWriter API.
- `SessionStartTransaction::Serialize` uses the same conditional `catalogVersion` and `TransactionNonce` behavior. It emits `slot` only when the stored slot value is less than 2. It may additionally emit the `inventory` and/or `playerbalance` keys according to the transaction object's flag bytes (inventory uses bit 0 of byte `+0x14`; playerbalance requires byte `+0x15 == 1`). Run #52 confirms that both keys pass a pointer to the literal `true` through the string-valued `RsonWriter` overload in both e161 and e173. The string helper composes the member value with a `%s` conversion and does not add quote characters in its own format template, so the supplied text is a raw value token at this internal serializer layer. This does not prove that the complete body is JSON or that the transport sends these bytes unchanged. The manager populates these flags for the GetBalance path; SessionRestart and GetBalance both call this serializer.
- The bodies were resolved by symbol in both engines: e161 `GameTransactionItems::Serialize` `0x027ad6c0`, `SessionStartTransaction::Serialize` `0x027b23fc`; e173 `GameTransactionItems::Serialize` `0x027cb7d8`, `SessionStartTransaction::Serialize` `0x027d0514`. The `SessionStartFlagValue` literal is at e161 `0x00167c06` and e173 `0x00167e39`, and both decode to `true`.

These are client serializer property names/control conditions, not proof of the final HTTP wire format. Run #54 exposes the named-value helper's formatting branch: when writer mode field `param_1[6] == 1`, it builds a JSON-shaped member prefix `"key":value`; the alternate mode builds `key=value`. Container finalization emits `]` for the array path and `}` for the object path. The helpers append formatted text into a bounded growable buffer and maintain delimiter/state flags. This establishes a JSON-shaped internal formatting mode, but not that GameTransactions selects that mode for every request or that the resulting buffer is sent unchanged. The string-valued overload delegates value formatting through a bounded variadic formatter. Its member template uses `%s` for the supplied value and contains no explicit quote or escape step in the helper body; the `inventory`/`playerbalance` callsites pass the raw token text `true`. Run #72 resolves the wrapper's variadic setup and lower core call addresses, but not the lower core's implementation. Escaping of arbitrary `TransactionNonce` content, exact formatter semantics, and complete scalar representation remain unproven. Keep final HTTP wire bytes unresolved.
**Run #54 RsonWriter helper evidence (artifact `17266611934`, both e161/e173):** `RsonWriter_WriteNamedValueA` formats named members as `"key":value` when `param_1[6] == 1`, and as `key=value` otherwise; `RsonWriter_WriteNamedValueB` uses the same prefix/delimiter state logic for its float-valued overload. `RsonWriter_ContainerFinish` closes the array/object container with `]`/`}` respectively. The helpers append to the writer's bounded buffer and update delimiter/error state. The string overload passes its value through a separate formatting call; no escaping routine is visible in this helper body. These findings recover an internal formatting branch, not the selected mode for each task or the final transport bytes. e161 targets: `0x028ab134`, `0x028ab7c4`, `0x028abc4c`; e173: `0x028c9270`, `0x028c9900`, `0x028c9d88`.

**String argument trace (Runs #54, #70, #72):** In both engines, `WriteNamedValueString` constructs the member format with a `%s` value conversion (`"%s\\\"%s\\\":%s"` in JSON-shaped mode, `%s%s=%s` in alternate mode), then formats the source string pointer (`*param_4`) as the value. The helper does this in two stages: first it writes a temporary format string into a 0x40-byte stack buffer from the delimiter/key arguments; then it uses that temporary format with the value pointer as the `%s` argument to write into a 0x400-byte stack buffer. The SessionStartTransaction callsites pass the literal `true` for `inventory`/`playerbalance`; the helper's value template leaves it unquoted. Run #72 artifact `17360902885` instruction exports show the wrapper (e161 `0x007f9274`, e173 `0x007ff494`) saves the ARM64 variadic argument registers (`x3`–`x7`, `q0`–`q7`) into a register-save area, constructs the `va_list`, and calls the lower formatter core (e161 `0x0291c00c`, e173 `0x0293a148`). The string helper itself has no intervening escape/quote call, but the lower formatter core has not yet been decompiled; do not yet conclude whether it applies any special transformation. Arbitrary-string escaping and final transport body bytes remain unresolved.

**Run #54 request-owner mode selection (e161/e173):** The stack `RsonWriter` passed by the manager owners has its mode field at writer offset `+0x18`, matching the `uint *param_1[6]` test in `WriteNamedValueA/B`. HeartBeat (`GameTransactionSessionMgr::SendHeartBeat`) sets `local_1058 = 1` in the writer rooted at `local_1070` before `GameTransactionItems::Serialize`; SessionRestart (`TriggerSessionRefresh`) sets `local_1048 = 1` in the writer rooted at `local_1060` before `SessionStartTransaction::Serialize`; GetBalance (`TriggerGetBalance`) sets `local_1058 = 1` in the writer rooted at `local_1070` before the same serializer. Thus these three manager paths select the helper’s mode-1 JSON-shaped member syntax. This identifies the writer’s internal mode, not the final HTTP byte stream.

**GetCatalog distinction:** its manager owner supplies a zeroed writer whose buffer pointer at `+0x08` is null and whose `+0x18` field (`local_58`) is `-1`, not `1`. In both engine `Configure` bodies, writer finalization is gated by virtual `+0xd0`; when that branch is taken, a null writer buffer causes immediate failure, and the later body-append path is also gated on a non-null writer buffer. Therefore this owner does not supply a populated `RsonWriter` payload for GetCatalog. Do not interpret the sentinel as mode 0. The GetCatalog task primary-vptr `+0xd0` entry resolves to `GFxASCharacter::GetMember` (e161 `0x007e9dec`, e173 `0x007f000c`), which returns `0`, so the writer-finalization branch is skipped for this task. This owner therefore supplies no populated RsonWriter body; the recovered GET selector is unchanged.

**Run #54 HTTP header helper evidence (artifact `17266611934`, both e161/e173):** Authorization helper e161 `0x02cfca04` / e173 `0x02d1d820` validates non-null name/value and nonzero value length, scans existing CRLF-delimited header lines for a case-insensitive name match, and if absent appends the trimmed name, `": "`, the supplied value bytes (bounded by the provided length), and `\r\n`. Content-Type helper B e161 `0x02cfc6b8` / e173 `0x02d1d4d4` similarly checks for an existing case-insensitive header name, trims the name/value, and appends `name: value\r\n` when absent. Content-Type helper A e161 `0x02cfc5ec` / e173 `0x02d1d408` only decompiles to a scan for an existing case-insensitive header name and has a `void` decompiler signature; it does not visibly append or expose a boolean result. Therefore the caller's short-circuit interpretation must not be treated as fully resolved until the call-site ABI/return register is checked. The helper bodies agree between e161/e173. These functions establish request-config header-buffer operations, not the final serialized HTTP header block or transport behavior.

**Run #52 base serializer and HTTP selector path:** e161 `GameTransactionBaseHttpTask::Serialize` (`0x027b30b0`) and e173 (`0x027d11c8`) only emit `GameVersion` as an RsonWriter field. The pseudocode for request setup is present in the large `ros-host-result-functions.c` files: `Configure` fills local config `+0x2c` from a virtual call at vtable `+0xa8`; e161 `FUN_02d795c4` / e173 `FUN_02d9a3e0` read that value and call e161 `FUN_02cfbdb0` / e173 `FUN_02d1cbcc`; those setters write it to request-builder `+0x4fc`. Run #52 owner pseudocode confirms primary vptr assignment at object offset 0 and the same object pointer passed into Configure. Comparing each primary AP with the vtable context resolves the selector provider: `GetHttpVerb()` returns 2 for HeartBeat, SessionRestart and GetBalance; GetCatalog's `+0xa8` entry points to `IsBuiltinPrototype()` which returns 1. This establishes POST for the first three and GET for GetCatalog. Do not equate every task's `+0xa8` target with the `GetHttpVerb` symbol.


**Run #52 direct request-setter evidence:** e161 `FUN_02cfbdb0` and e173 `FUN_02d1cbcc` assign their second argument directly into request-builder field `+0x4fc`. The selector argument is propagated by `FUN_02d795c4` / `FUN_02d9a3e0` from config `+0x2c`, which `Configure` obtains from virtual `+0xa8`. The recovered concrete primary vptrs resolve that virtual to `GetHttpVerb()` (return 2) for HeartBeat, SessionRestart and GetBalance, and to `IsBuiltinPrototype()` (return 1) for GetCatalog. The task-specific mapping is POST / POST / POST / GET respectively.

**Run #49 response evidence:** the common base `ProcessResponse` parses a numeric `Status`, calls three virtual response-field parsers, and on non-success status requires `ResponseCode`, maps it through `GetTransactionEventErrorCode`, and enters session-manager recovery/error branches. The HeartBeat success handler requires `timeIntervalSec`, parses it as an unsigned value (including a hexadecimal-string path), multiplies by 1000 and stores the millisecond interval. The GetBalance success handler optionally deserializes `playerBalance` and `inventoryItems` into `PlayerBalance` and `InventoryItemSet`. The GetCatalog response override examines `Error`, has a bounded response-buffer path and uses `0x5005` on its error path; its complete success semantics are not recovered. SessionRestart's success handler dispatches a virtual callback through the supplied reader object. These findings are native parser behavior, not proof of the wire format or complete response schema.

**Implementation boundary:** Run #52 resolves the request selector path to `+0x4fc` and proves task-specific methods: HeartBeat, SessionRestart and GetBalance use selector 2 (POST); GetCatalog uses selector 1 (GET). Run #53 resolves the normal token policy using each task's constructor-installed primary AP: HeartBeat and GetBalance select GSTOKEN; GetCatalog and SessionRestart select RSACCESS. Preserve the separate early-return guard path and do not treat the normal scheme mapping as unconditional when its engine-specific guard global is nonzero. Base `Serialize` only writes `GameVersion`. SessionStart `inventory`/`playerbalance` pass string literal `"true"` to RsonWriter, while concrete wire encoding remains unproven. Do not invent remaining URL components or complete response schemas.

### 6.5 Generic URL composition (Run #55, e161/e173)

The `rlHttpTask` HTTP-base secondary-vtable slot 32 assembles a URL in both payloads (e161 `FUN_02d78de4` at `0x02d78de4`; e173 `FUN_02d99c00` at `0x02d99c00`). The function obtains a host string through a virtual callback at byte offset `+0x68`, obtains a path into a bounded 256-byte temporary buffer through a callback at `+0x70`, and queries a boolean callback at `+0x58` (its semantic name is not recovered; the compositor uses its low bit as the scheme switch). When the host is non-null, the path callback succeeds, and the destination capacity is sufficient, it writes `https://<host>/<path>` when that callback is nonzero, otherwise `http://<host>/<path>`. If the required host/path/capacity checks fail, it clears the destination's first byte. The e161 and e173 implementations have the same control flow and formatting template.

This confirms a generic URL-composition layer and the HTTP/HTTPS branch. The concrete GameTransactions service-path builder is recovered separately in §6.6 below; the URL compositor still consumes host/path callback values and does not itself prove how the concrete authority is selected. No port is explicitly added by this formatter, though the host callback may return a string containing additional authority data. This function does not show the final HTTP send/transport operation.

### 6.6 Generic HTTP task lifecycle, request construction, and Rson string formatter (Runs #56–59, e161/e173)

The focused `NULLGameTransactionHttpTask::Start/Update` targets (e161 `0x027b3bac` / `0x027b3c38`; e173 `0x027d1cc4` / `0x027d1d50`) are not the normal GameTransactions HTTP-base implementations. In the concrete GameTransactions primary vtables examined (including SessionRestart and GetBalance in both payloads), the primary-vtable byte offset `+0x48` resolves to `GameTransactionBaseHttpTask::Finish` (e161 `0x027af2d0`; e173 `0x027cd3e8`). In the separate `NULLGameTransactionHttpTask` vtable, the same offset instead resolves to e161 `FUN_02d798a8` / e173 `FUN_02d9a6c4`; both routines update the completion/result fields, remove the task from the `rlTaskBase` status map, null the status pointer, set task state `+0x18` to 2, and clear a flag at `+0x7bc`. Thus the `+0x48` callback is a task completion/finalization path, not the HTTP transport entry point. Do not infer one callback target from another class's vtable.

The normal GameTransactions HTTP-base vtable uses e161 Start `FUN_02d797e0` / Update `FUN_02d799cc`, and e173 Start `FUN_02d9a5fc` / Update `FUN_02d9a7e8`. Start sets task state `+0x18` to 1 if needed, records monotonic time at `+0x7a8`, then calls request-subobject helpers on `this + 0x14`: e161 `FUN_02cfc1f0` followed by `FUN_02cfb8e8`; e173 `FUN_02d1d00c` followed by `FUN_02d1c704`. The request-side pointer at `+0xb8` is consulted by the Start helper through virtual `+0x10` and, conditionally, `+0x30`; the poller later calls the same object's virtual `+0x50` with the HTTP status and response-header bytes. This is evidence of a callback/delegate path, not proof of a transport manager. The first helper validates the method selector at request `+0x4fc` (valid range 1–5 in this path), checks request state/flags, and either enters an internal linked-list/queue path (links at offsets `+0xa0/+0xa8`, increments its count, clears the current handle pointer, sets `+0x5e4=-1`, and sets flag bit 1 at `+0x6a0`), or returns an error through `FUN_02cfc310` / `FUN_02d1d12c`. The second helper handles prior callback/resource handles and resets a broad set of request state, queue, and timer fields; its body does not show a recognizable HTTP send call. Start then updates a lock/state pair at task `+0x7b0/+0x7b4` and calls the task's primary-vtable `+0x48` callback with `(0, -1)`. Neither Start helper has been proven to perform the outbound send.

Update decrements the task timeout, invokes the request-subobject poll helper (`FUN_02cfe304` e161; `FUN_02d1f120` e173), and runs a state machine using request fields `+0x5bc` and `+0x5c0`, with timeout bookkeeping around `+0x5a4/+0x5a8/+0x5b0`. It reads the HTTP status string when needed, handles redirects via `rage::netHttpRequest::Redirect`, inspects response headers including `Transfer-Encoding` and `Content-Length`, distinguishes `chunked` and `identity` transfer encodings, and processes response data. The outer task Update drains response data in chunks up to `0x2000` bytes into task response buffer fields around `+0x770`, then dispatches completion through primary-vtable `+0x48`.

Run #58 decompiled the state-6 helper (e161 `FUN_02cff1c4`; e173 `FUN_02d1ffe0`). When request state `+0x5bc` is 6, this helper allocates a `datGrowBuffer` (initial capacity `0x100`) and constructs the outbound HTTP/1.1 request preamble: method selector `+0x4fc` selects the method string, target/path comes from `+0x518`, and host comes from `+0x510`; the Host header includes the explicit port only when the configured port is not the default/implicit `0`, `80`, or `443`. It can add a `Range: bytes=...` header, chooses `Transfer-Encoding: chunked` or computes `Content-Length` from the queued body segments, adds the configured User-Agent and custom header bytes, then appends the terminating CRLF. The e161 implementation hands the completed buffer pointer and used length, method field `+0x5b8`, derived timeout, and a side-buffer pointer to `FUN_02d0239c`; e173 makes the equivalent call to `FUN_02d231b8`. Runs #59–60 recovered these dispatch bodies and manager-submit queue insertion/wakeup; at that historical stage, actual socket transmission was still unresolved. Run #62 subsequently recovered the worker dequeue, connect and socket-write paths documented below. On the failure path the corresponding handle-release helper (`FUN_02cfbc9c` / `FUN_02d1cab8`) cancels any active operation, destroys/releases the operation object, and returns it through the request-manager virtual callback at `+0x28` when manager pointer `+0x5c8` exists; allocator fallback remains partly unresolved. Run #59 artifact `17301352477` contains the e161/e173 dispatch and release-helper decompilations.
An independent second call path to the same manager is present in the state-4 poll helper: e161 `FUN_02cfedec` and e173 `FUN_02d1fc08` each prepare the operation record rooted at request `+0x5f0` and call the same manager-submit target (`FUN_02d21650` / `FUN_02d4246c`). These records include the host pointer from request `+0x510`, a selected port (default 443 when mode `+0x504` is 2, otherwise 80, overridden by a nonzero `+0x5ec`), the object pointer at `+0x698`, a timeout rounded to the next 1000 ms, and state/handle fields. This shows the manager entrypoints are shared asynchronous-operation submission paths used by more than the serialized-request dispatch; it does not identify the manager as a socket writer or prove body transmission.
The same state-4 path also calls e161 `FUN_02d214f0` and e173 `FUN_02d4230c` with the request value at `+0x5e8`, the selected port, and an output parameter before populating the operation record. These helper bodies were not included in Run #60; Run #62 later recovered them and confirmed nonblocking IPv4 TCP socket creation and `connect()` setup, as summarized below.

Run #60 decompiled the manager-submit bodies in both payloads (artifact `17314157533`): e161 `FUN_02d21650` and e173 `FUN_02d4246c`. Each first checks an engine-specific initialized flag (`DAT_0465f7c0` / `DAT_04694bc0` must equal 1), allocates a sequence ID under `LOAcquire/LORelease`, and stores it at operation-record `+0x54`. It then locks `rage::s_CsPendingOpsList` when non-null, rechecks initialization, and appends the operation to `rage::netTcp::sm_PendingOpList`: the prior tail's `+0x58` points to the new record, the new record's `+0x60` points back to the prior tail, and the head is set when the list was empty. It updates the tail pointer and pending count (e161 `DAT_0478fad0/DAT_0478fad8`; e173 `DAT_047c4ed0/DAT_047c4ed8`) before releasing the list mutex. If the worker coordinator exists (e161 `DAT_0478f970`; e173 `DAT_047c4d70`), the function locks its mutex, sets the decompiler-visible signal/state field (`this[0x58] = 1`), unlocks, and calls `condition_variable::notify_one()` on the condition variable expressed as `this + 0x28`. If the runtime sentinel is `-1` (`DAT_0338c068` / `DAT_033ae9a8`), it invokes the corresponding error helper (`FUN_02d21af8` / `FUN_02d42914`) with status arguments and returns failure. These matching bodies established asynchronous queue insertion and worker notification; at the time of Run #60 the consumer was not yet known. Run #62 subsequently identified the worker event loops, dequeue, and outbound socket write paths below.

Run #61 (artifact `17316092963`) exports direct XREF owners for `rage::netTcp::sm_PendingOpList`, `rage::s_CsPendingOpsList`, and the worker-coordinator global in both payloads. It identifies e161 `FUN_02d13438` / e173 `FUN_02d34254` as subsystem shutdown/teardown paths: they walk the internal pending list and TCP pending-op list, report cancellation for active operations, clear the initialized flag, signal the worker condition variable, join the worker thread when present, and release its thread object. They are not the normal operation-processing loop. e161 `FUN_02d21788` / e173 `FUN_02d425a4` are per-index cancellation paths: they update the corresponding indexed slot and traverse both pending lists to report cancellation for records whose slot/index field at `+0x04` matches the supplied index. e161 `FUN_02d21af8` / e173 `FUN_02d42914` are sequence-ID completion/removal helpers: they search the internal and TCP pending lists by operation sequence ID at record `+0x54`, unlink the matching operation, decrement the relevant pending counts, update its result/status fields, and invoke the slot-cancellation helper when required. At the Run #61 stage the XREF table also contained executable references without a function owner near e161 `0x02d2215c`, `0x02d22228`, `0x02d222a8` and e173 `0x02d42f78`, `0x02d43044`, `0x02d430c4`. Run #64 subsequently resolved the worker callback function bodies enclosing the queue references; the old no-function XREF addresses are instruction sites inside those callback functions, not separate worker-loop entrypoints.
Run #62 (artifact `17319106979`) recovers the thread-start helpers: e161 `FUN_02d0f3c0` and e173 `FUN_02d301dc` block signal 13 (`SIGPIPE`), acquire the subsystem mutex, and when the thread-handle sentinel is `-1` pass a callback address to the engine thread launcher (`FUN_0293b6e8` / `FUN_02959824`) with thread name `RageNetTcpWorker`; the callback entry addresses are `0x02d22084` / `0x02d42ea0`, and the initialized flag is set after launch. Run #64 (artifact `17320261594`) directly decompiles these callback entries as e161 `FUN_02d22084` and e173 `FUN_02d42ea0`. Those callback functions contain the normal worker event loop itself: they wait on the coordinator condition variable when idle, drain `sm_PendingOpList` under the relevant mutexes, unlink queued records into the active-operation list, update pending/active counts, poll up to 64 connection slots with `select()`, process socket readiness and operation state, and check the shutdown/initialized flags. The earlier XREF sites `0x02d22228` / `0x02d43044` lie within these callback bodies and should not be named as separate worker functions.

The outbound operation path is now visible end-to-end through the queue consumer. The dispatch routines e161 `FUN_02d0239c` and e173 `FUN_02d231b8` store the supplied buffer pointer, byte length, and initial offset in the operation record, set its worker state to 3 (write), and submit it to the same manager queue. In the worker's state-3 writable-socket branch, the plain socket case calls `sendto(fd, buffer + offset, length - offset, 0, NULL, 0)` on the connected socket; when the per-slot transport object exists it calls the secure wrapper (e161 `FUN_02e8ba98`; e173 `FUN_02eadb50`) and advances using its reported byte count. The worker updates the operation offset and byte counters and completes it by sequence ID once the queued buffer is fully written. Run #62 artifact `17319106979` proves transmission of the queued operation buffer. It also shows this buffer is not necessarily the entire GameTransactions body: `GameTransactionBaseHttpTask::Configure` (e161 `0x027b2f88`; e173 `0x027d10a0`) invokes the concrete Rson serializer, then appends the writer output pointer (`RsonWriter +0x08`) and used length (`+0x10`) through e161 `FUN_02cfcdec` / e173 `FUN_02d1dc08`. Those helpers accumulate bytes into `datGrowBuffer` body segments; once used length reaches `0xcc` (204 bytes), they link the segment to the request list and allocate another buffer with initial capacity `0x100`. The HTTP header preamble and body segments are therefore dispatched as separate write operations.

The request poll state-7/8 helper (e161 `FUN_02cff88c`; e173 `FUN_02d206a8`) drains body segments sequentially after each active write completes: it removes the head segment, decrements the pending segment count, and calls e161 `FUN_02d02518` / e173 `FUN_02d23334` to submit the next segment as another operation. When the segment list is empty and chunked mode is selected, the caller invokes e161 `FUN_02d01a10` / e173 `FUN_02d2282c`. These routines only allocate and initialize a fresh, empty `datGrowBuffer` with `0x100` capacity. The caller then sets request state 8 and invokes the segment dispatcher with its final-segment flag. Run #65 artifact `17320702360` reads the static dispatcher input as bytes `25 78 0d 0a` (`%x\\r\\n`) in both builds (e161 `DAT_0019a195`; e173 `DAT_0019ad1d`). Run #66 artifact `17322328016` decompiles the formatter wrappers: e161 `FUN_00b8a150` / e173 `FUN_00b9037c` forward the format string and variadic argument area to `rage::vformatf_n(destination, 0x40, format, &va_list)`, returning the destination buffer. The dispatcher measures and appends that formatted string, then adds another `\\r\\n` (2 bytes) before submitting the resulting buffer through the normal async write path. Run #71 artifact `17360412531` exports the complete ARM64 instruction ranges for both dispatchers (`ros-http-chunk-dispatch-instructions.tsv`). At e161 `0x02d02564` / e173 `0x02d23380`, the dispatcher loads the segment's used byte length from `[x1 + 0x0c]` into `w2`; it then sets `x0` to the destination stack buffer and `x1` to the `%x\\r\\n` format string immediately before calling the formatter wrapper (e161 `0x02d025a0`; e173 `0x02d233bc`). No intervening instruction overwrites `x2`. Under the ARM64 AAPCS64 variadic calling convention, `x2` is therefore the first variadic argument consumed by `%x`: the formatted hexadecimal field is the segment byte length, not the final-segment flag. This is identical in both payloads. The third dispatcher argument is separately saved in `w8` and used only to permit a zero-length segment when its low bit is set; prefix formatting remains gated by request field `+0x668 == 1`. The dispatcher then appends a further CRLF and submits the formatted prefix plus CRLF as a separate write buffer. The finalizer itself only creates an empty buffer, but the caller/dispatcher sequence together proves the terminal chunk on this chunked finalization path: the caller enters request state 8 and passes the final-segment flag; the dispatcher permits the zero-length segment, loads its used length (zero) into `w2`, formats `%x\\r\\n` with that value (`0\\r\\n`), appends the separate two-byte CRLF, and submits the resulting buffer. The emitted terminal bytes are therefore `30 0d 0a 0d 0a` (`0\\r\\n\\r\\n`). This is established in both e161 and e173; prefix formatting still depends on request field `+0x668 == 1`.

The state-2 readable-socket branch is the receive side, not the send side: it calls e161 `FUN_02d02660` / e173 `FUN_02d2347c`, whose bodies use `recvfrom()` for the plain-socket case and the secure read wrapper when a transport object exists. Run #64 artifact `17320261594` decompiles both secure wrappers; Run #65 artifact `17320702360` recovers their lower TLS helpers. The secure write wrappers (e161 `FUN_02e8ba98`; e173 `FUN_02eadb50`) perform `wolfSSL_accept()` when handshake state requires it, then feed outbound bytes into custom record-building helpers e161 `FUN_02e840e0` / e173 `FUN_02ea6198`, with record-buffer preparation e161 `FUN_02e83ecc` / e173 `FUN_02ea5f84`, and flushing e161 `FUN_02e84a58` / e173 `FUN_02ea6b10`. The feed path constructs internal TLS record headers with 5-byte or 13-byte overhead depending on flags/mode and copies the application payload into the internal output buffer; the prepare helper expands/reallocates that buffer and preserves pending bytes. The flush helper sends pending bytes using a callback pointer at TLS connection object offset `+0x58`, advances its internal offset/count on positive byte counts, and treats callback return `-4` as a retry/backpressure condition. Run #67 artifact `17349330823` proves that the connection constructor copies the TLS context field `+0xb8` into connection field `+0x58`. Run #69 artifact `17355519916` resolves the context-field assignment in both builds: e161 `FUN_02e7f000` writes `PTR_FUN_032c76e8` to context `+0xb8` by default, but selects `PTR_LAB_032c7700` when `*param_2 == -2`; e173 `FUN_02ea10b8` analogously writes `PTR_FUN_032e9b40` by default and selects `PTR_LAB_032e9b58` for the same condition. Run #70 artifact `17357344230` resolves the four slots: e161 default `032c76e8 -> 0x02e98e54` (`FUN_02e98e54`), alternate `032c7700 -> 0x02e990b4` (`FUN_02e990b4`); e173 default `032e9b40 -> 0x02ebaf0c` (`FUN_02ebaf0c`), alternate `032e9b58 -> 0x02ebb16c` (`FUN_02ebb16c`). The default callbacks call `sendto(*param_4, buffer, length, flags, NULL, 0)`; the alternate callbacks call `sendto(param_4[5], buffer, length, flags, *(sockaddr **)(param_4+2), *param_4)`. Both obtain flags from TLS object `+0xe80`, return nonnegative byte counts unchanged, and map errno values `4 -> -4`, `11 -> -2`, `32` or `103 -> -5`, `104 -> -3`, and all other errors to `-1`. The four bodies are structurally identical across e161/e173. This establishes connected-socket and explicit-address sendto callback forms; it does not by itself resolve how the alternate address tuple is populated or how every negative sentinel is handled by the upper TLS state machine. The helper pipeline does not expose a direct `wolfSSL_write()` call in the recovered pseudocode. The secure read wrappers (e161 `FUN_02e8bdc8`; e173 `FUN_02eade80`) use read-decode helpers e161 `FUN_02e87e74` / e173 `FUN_02ea9f2c` to process incoming TLS records, then copy decrypted bytes from their internal read buffer (`+0xcd8`, remaining count `+0xce0`) to the caller. The read-decode functions parse TLS record header fields and invoke lower record/cipher processing, but their full cipher-mode/record-type mapping and socket callback remain unresolved; no direct `wolfSSL_read()` call appears in the wrapper pseudocode. The handshake helpers are e161 `FUN_02e7c134` / e173 `FUN_02e9e1ec` and implement a multi-stage state machine. The plain-socket state-3 branch still uses `sendto()` on the connected socket, while the TLS branch writes via the custom callback pipeline above. The state-4 connection helpers e161 `FUN_02d214f0` and e173 `FUN_02d4230c` create IPv4 TCP sockets (`socket(2, 1, 6)`), set nonblocking mode with `fcntl`, configure socket options, and call `connect()`, treating in-progress/would-block errors as asynchronous setup rather than immediate failure.

The TLS subsystem bootstrap also has a `rosHost`-dependent setup path in both builds. During host/network subsystem initialization, after the TLS global initializer succeeds, it tests an additional flag and whether the configured host string is non-empty. When both conditions hold, e161 `FUN_02d21dfc` / e173 `FUN_02d42c18` builds one TLS context profile and the caller reads embedded data beginning at e161 `DAT_002428a0` / e173 `DAT_00243178` into that context through e161 `FUN_02e7d008` / e173 `FUN_02e9f0c0`, in a loop bounded by `0x3d2a` bytes. If `rosHost` is absent/empty or the guard is not taken, the alternate context helpers e161 `FUN_02d21f40` / e173 `FUN_02d42d5c` are selected. The two profile constructors pass different immediate config words (`0x10303` versus `0x1010303`) to lower TLS context factory helpers (`FUN_02e7bbd0` e161 / `FUN_02e9dc88` e173) and set different low flag bits in the returned context. Run #69 resolves how the resulting context receives its outbound callback: its object initializer assigns the callback global slots described in the next paragraph. The semantic meaning of the immediate config words and exact encoding/content of the embedded blob remain unresolved; do not interpret the values as a specific TLS protocol version without further evidence.
The worker's connection-setup path shows where the per-connection TLS object is created from the bootstrap context. After a connection slot has a context pointer (`lVar17` from the host-init profile helpers), the worker obtains an allocator (preferentially through the object at `lVar17+0x90`), allocates `0x15a0` bytes, and calls e161 `FUN_02e80194(new_object, lVar17, 0)` / e173 `FUN_02ea224c(new_object, lVar17, 0)`. On success it stores the object in the per-slot TLS-object array, writes the socket descriptor at object `+0xe74`, and sets internal poll/descriptor field pointers at `+0x20` and `+0x28` (or the alternate `+0xd88` layout when flag bit 0 at `+0x100a` is set). On setup failure it releases the object/context association through e161 `FUN_02e82d58` / e173 `FUN_02ea4e10`. Run #67 artifact `17349330823` proves that e161 `FUN_02e80194` and e173 `FUN_02ea224c` copy context `param_2[0x17]` (byte offset `+0xb8`) into connection `param_1[0xb]` (byte offset `+0x58`), and copy context `param_2[0x16]` into connection `+0x50`. Run #69 identifies the callback selection in the context initializer; Run #70 (artifact `17357344230`) resolves the corresponding four function pointers and decompiles their bodies as the `sendto()` wrappers described above. Therefore the worker does not assign the callback: the context initializer chooses the default or alternate function, and the connection constructor transfers that pointer unchanged from context `+0xb8` to TLS connection `+0x58`, which the flush helper invokes. The constructors otherwise initialize a `0x15a0`-byte object and build its internal buffers/state from the context.

The GameTransactions base request profile is confirmed in both payloads: `GameTransactionBaseHttpTask::GetHttpVerb()` (e161 `0x0081dae0`; e173 `0x00823d00`) returns selector `2`, which the shared method table maps to `POST`; `ContentType()` (e161 `0x027b2dcc`; e173 `0x027d0ee4`) returns `Content-Type: application/text\r\n`. The base service identity methods return `GamePlayServices` and `GameTransactions.asmx`. The base service-path builder (e161 `0x027b2ee8`; e173 `0x027d1000`) formats `"%s/%d/%s/%s/%s"` from a global `rlTitleId` string pointer (`DAT_047afdc0` / `DAT_047e51c0`), an integer at that struct `+0x10`, then three virtual results. `rage::rlInit()` (e161 `0x02d43ac4`; e173 `0x02d648e0`) copies `0x250` bytes from its `rlTitleId*` argument into static storage (`DAT_0479220a` / `DAT_047c760a`) and points the global at that copy (`DAT_047afdc0` / `DAT_047e51c0`). Run #76 artifact `17417956463` provides the full caller instruction range: e161 `FUN_02580b6c` and e173 `FUN_0259e1fc` construct a source structure at `sp+0xc00`, including a bounded copy (up to `0x3f` bytes) from a runtime string pointer into offset `+0xc5`, then call e161 `FUN_02d8cc70` / e173 `FUN_02dada8c` with that structure and additional runtime/config arguments. The caller then copies `0x250` bytes from `sp+0xc00` to `sp+0x9b0` and calls `rage::rlInit` with the latter pointer as argument 3 and a flags-derived `w3` value of `0x11` or `0x12`. Run #78 artifact `17418948545` decompiles the builders e161 `FUN_02d8cc70` / e173 `FUN_02dada8c`. In the special `lanoire` branch they copy the input string into the first 16-byte field (up to 15 characters plus NUL), and assign argument 4 to +0x10, argument 3 to +0x14, argument 6 to +0x60 and argument 7 to +0x68. Other inputs follow a separate branch involving the string at +0x6c and an `A` search. Concrete runtime prefix/version values remain unresolved; the special branch is not necessarily taken. Mapping the primary task vtables (e161 address point `0x03276ff0`; e173 `0x03299148`) resolves the virtual calls: `+0x90` is `GetServerAppName()` (`GamePlayServices`), `+0xa0` is `GetServiceName()` (`GameTransactions.asmx`), and `+0x88` is the concrete `GetServiceEndpoint()`. The resulting path shape is `<rlTitleId-prefix>/<rlTitleId-version>/GamePlayServices/GameTransactions.asmx/<endpoint>`. Concrete endpoint strings recovered in both builds are `UpdateData` (HeartBeat: e161 `0x027b68ec`, e173 `0x027d4a04`), `GetCatalog` (e161 `0x027b6ddc`, e173 `0x027d4ef4`), `SessionStart` (e161 `0x027b6e84`, e173 `0x027d4f9c`), `SessionRestart` (e161 `0x027b6f2c`, e173 `0x027d5044`), and `GetBalance` (e161 `0x027b6fd4`, e173 `0x027d50ec`). Separately, HTTP base vtable slot 29 uses e161 `FUN_02d8c014` / e173 `FUN_02dace30` to resolve the host: it first checks a task-identity lookup table; otherwise it selects the configured `rosHost` value (`DAT_047b0050` / `DAT_047e5450`) or falls back when empty to `roscaelifer.thevakhovske.eu.org`. If the task's slot-`+0x58` predicate is true and `rlTitleId+0x20c` is non-empty, the helper formats the host as `<rlTitleId+0x20c>-<selected-host>`. This hostname logic is separate from the path's leading prefix/version fields. `GameTransactionBaseHttpTask::ApplyServiceTokenHeader()` also reveals two conditional `Authorization` value schemes in both builds (e161 `0x027b3928`; e173 `0x027d1a40`): one branch prefixes a per-service access token with `RSACCESS token=`, while the session-manager branch prefixes its token with `GSTOKEN token=`; each non-empty value is passed to the request header helper under the name `Authorization`. The shared Authorization/header helper (e161 `FUN_02cfca04`; e173 `FUN_02d1d820`) validates request-header state, scans existing CRLF-delimited header lines, compares existing names case-insensitively, and declines to add a duplicate name; otherwise it appends the trimmed header name, `: `, exactly `param_4` value bytes, and `\r\n` to the request header buffer. Token values themselves were not recovered. The returned content type is the base default, and task-specific overrides have not been excluded.

A separate shared request-builder path assembles named body fields: e161 `FUN_02cfcd00` and e173 `FUN_02d1db1c` append a `name=` field prefix into the same body-buffer pipeline via `FUN_02cfcdec` / `FUN_02d1dc08`, optionally followed by encoded value bytes. Their value encoders are e161 `FUN_02cfd0b0` and e173 `FUN_02d1decc`: spaces become `+`, ASCII alphanumerics plus `-`, `.`, `_`, and `~` are passed through, and other bytes are emitted as `%` plus two lowercase hexadecimal digits. This establishes form-style percent encoding for callsites that use this helper (examples include `ticket`, `audience`, `ttlminutes`, `launchToken`, `maxMessages`); it is a distinct builder path and must not be projected onto the RsonWriter GameTransactions body without a direct callsite.

The earlier `NULLGameTransactionHttpTask::Start/Update` findings remain distinct: those routines update counters/timers and invoke the `NULLGameTransactionHttpTask`-specific `+0x48` finalizer; they do not expose the normal concrete GameTransactions request setup path.

Run #64 also recovers the RsonWriter container and named-value helpers in both builds: e161 `FUN_028aae30` / `FUN_028ab134` / `FUN_028aba08` and e173 `FUN_028c8f6c` / `FUN_028c9270` / `FUN_028c9b44`. The container-finish helper writes closing byte `]` or `}` according to its writer mode. The named-value helpers choose either a quoted-key/colon form (key enclosed in double quotes, followed by `:` and the value) or a `key=value` form based on writer state; the string-value helper formats the supplied string through `rage::vformatf_n()` and appends the resulting bytes to the writer buffer. Run #65's `ros-http-protocol-constants.tsv` confirms the writer punctuation inputs are identical between builds: prefix A is an empty string (e161 `0019b3fe`; e173 `0019bf86`) and prefix B is a comma byte `2c` (e161 `001936e6`; e173 `0019421a`), selected according to writer flags. **Lower formatter semantics (Run #73 artifact `17361995198`, both engines):** The recovered `rage::vformatf_n` body is present in `ros-http-task-base-vtable-functions.c` at e161 `0x0291c00c` and e173 `0x0293a148`. It NUL-terminates the destination, scans the format string only when it contains `I`, rewrites Microsoft-style `%I` length modifiers (`%I64` to `ll`, `%I32` to no length modifier, other `%I` forms to `z`) into a 1024-byte temporary format buffer, then copies the `va_list` register-save area and calls `vsnprintf(destination, capacity, format, &va_list)`. The e161/e173 bodies are structurally identical. There is no JSON/string escaping pass: `%s` values are formatted as ordinary C strings by `vsnprintf`. Consequently, the Rson string helper's `%s` value is not escaped by this lower formatter; do not assume quotes, backslash escaping, or control-character escaping are added here. This closes the formatter-level escaping question, but does not by itself provide runtime `TransactionNonce` bytes or a native captured request fixture.
The base `GameTransactionBaseHttpTask::Serialize` (e161 `0x027b30b0`; e173 `0x027d11c8`) also contributes a numeric `GameVersion` field before the concrete serializer runs. It lazily obtains the global version string if the stored pointer is empty, parses it with `sscanf("%f", ...)`, and passes the resulting 32-bit float to RsonWriter's float-valued named-field helper (e161 `FUN_028abc4c`; e173 `FUN_028c9d88`). This is distinct from the transaction-level integer `catalogVersion` field described below. The RsonWriter's named-value helper A accepts a 32-bit integer pointer (e161 `FUN_028ab7c4`; e173 `FUN_028c9900`), while helper B accepts a `float*`; both build the field framing according to the active writer mode, then format and append the scalar.
Concrete serializer bodies in Run #64 provide two matching e161/e173 payload examples. `NetworkGameTransactions::GameTransactionItems::Serialize` (e161 `FUN_027ad6c0`; e173 `FUN_027cb7d8`) conditionally emits numeric `catalogVersion`; emits string `TransactionNonce` only when `GameTransactionSessionMgr::Get()->state` at `+0x18` is 8 and the nonce pointer is non-null; emits numeric `slot`; and opens an `items` container when the count is nonzero and writer state permits it. Each item is serialized as an object with numeric `itemId`, `value`, and `price` members, then the object and outer container are closed. The code iterates the item array in 12-byte records and rejects writer nesting depth above 32. `SessionStartTransaction::Serialize` (e161 `FUN_027b23fc`; e173 `FUN_027d0514`) similarly conditionally emits numeric `catalogVersion` and string `TransactionNonce`; it writes numeric `slot` only when the slot value is below 2, and conditionally emits the string-valued field `inventory` or `playerbalance` with value `true` according to its flag/state checks. These are concrete serializer examples, not a complete schema for every transaction. The actual punctuation/quoting representation still depends on RsonWriter mode, and the `catalogVersion` source values, nonce contents, and runtime item values are dynamic.
The matching response path is also partially recovered in both builds. `GameTransactionBaseHttpTask::ProcessResponse` (e161 `0x027b31f8`; e173 `0x027d1310`) parses the response through `RsonReader`, requires a root `Status` field, converts it to an integer, and runs the shared task/session result hooks. When `Status == 1`, it follows the success path (including a session-manager state check and a task-specific success predicate); otherwise it requires `ResponseCode`, parses it as a value/hash, maps it through `GetTransactionEventErrorCode`, and applies selected session/catalog-refresh error handling before calling the task error hook. This establishes `Status` and `ResponseCode` as base response-envelope fields but does not define every server error code or endpoint-specific response shape.

**Run #74 — common response error-code mapper (e161/e173):** GameTransactionBaseHttpTask::GetTransactionEventErrorCode is recovered at e161 0x027b3558 and e173 0x027d1670. The decompiled bodies are identical. The argument is compared as a 32-bit ResponseCode hash; the mapper returns the following event-code integers:

| Event code | ResponseCode hash (uint32) | Event code | ResponseCode hash (uint32) |
|---:|---:|---:|---:|
| 0 | 0xae0f460b | 16 | 0x3ef00d26 |
| 1 | 0x17a4780e | 17 | 0x428b9a9a |
| 2 | 0x05ee3c76 | 18 | 0x3fc077f2 |
| 3 | 0x0de7c974 | 19 | 0x27e0c1cf |
| 4 | 0x056df61f | 20 | 0x265488c1 |
| 5 | 0x7e3b392e | 21 | 0x2b92cd38 |
| 6 | 0xf695f0a4 | 22 | 0xf1011922 |
| 7 | 0xab0603bc | 23 | 0x02847290 |
| 8 | 0xde9919a6 | 24 | 0x1064b68e |
| 9 | 0x1ae73071 | 25 | 0xe8f6a62b |
| 10 | 0xaaf1edc5 | 26 | 0xae309aa7 |
| 11 | 0xce55b13c | 27 | 0x7344d255 |
| 12 | 0x7685f402 | 28 | 0xdd64b5fe |
| 13 | 0x096c98b0 | 29 | 0x15c1301e |
| 14 | 0xeced9e87 | 30 | 0xd3f91e36 |
| 15 | 0x1cd73f03 | | |

All 31 output values 0–30 occur exactly once; an unrecognized hash returns 0xffffffff (-1). Searches across the 62 files in Run #74's artifact did not recover readable symbolic names for these hash constants, so the table records raw hash-to-integer behavior only and does not assign error descriptions.

The response handler also branches on the raw hash, not the mapped event integer. When the session-manager state is 0 or 2–8, raw hash 0xce55b13c invokes task virtual +0xe0 and triggers GameTransactionSessionMgr::TriggerCatalogRefresh if that callback succeeds. Hashes 0x1cd73f03, 0x3ef00d26, 0x7685f402, and 0x428b9a9a invoke virtual +0xd8; on success, session-manager byte +0x0b is set to 1 (subject to a second state check). Independently, three raw hashes invoke GameTransactionSessionMgr::Bail(..., 0x1000): 0x7344d255 → (state 9, reason 0x1d), 0x15c1301e → (state 0x0d, reason 0x1f), and 0xae309aa7 → (state 9, reason 0x1c). These special cases are identical in e161/e173. They establish client-side recovery actions, not the server-side meaning of each ResponseCode hash.

Two endpoint success examples are explicit. `HeartBeatGameTransactionHttpTask::ProcessSuccess` (e161 `0x027aefe4`; e173 `0x027cd0fc`) reads `timeIntervalSec`, parses decimal unsigned seconds (also accepting a `0x`/`0X` hexadecimal textual form), and stores the value multiplied by 1000 in the task's interval field, i.e. milliseconds. `GetBalanceGameTransactionHttpTask::ProcessSuccess` (e161 `0x027afac0`; e173 `0x027cdbd8`) accepts optional `playerBalance` and `inventoryItems` members; when present it passes them to `NetworkGameTransactions::PlayerBalance::Deserialize` and `NetworkGameTransactions::InventoryItemSet::Deserialize`, respectively. `GetCatalogGameTransactionHttpTask::ProcessResponse` is a separate parser (e161 `0x027adba0`; e173 `0x027cbcb8`): it rejects null/zero-length input, and for response lengths below 3000 bytes it constructs an RsonReader and looks up an `Error` member. A special matching configuration/version state treats that parsed branch as success; otherwise it enters a catalog-specific fallback path with error code `0x5005`, which can allocate/copy the raw response into a global catalog buffer and pass it to an asynchronous catalog queue-submission helper (e161 `FUN_0292868c`; e173 `FUN_029467c8`). This `Error`-member and raw-buffer handling is not the base `Status`/`ResponseCode` envelope and is a GetCatalog-specific exception. Run #73 artifact `17361995198` decompiles both helpers. Their bodies do not inspect catalog bytes or validate a catalog schema: they lock a mutex, check a queue-enabled flag and that the work item's state is 1 or 2, link the item into a doubly-linked queue, increment queue/sequence counters, set the item's state to 1, clear a low flag bit, increment a waiter/reference counter when present, and wake a worker via `syscall(0x62, ..., 0x81, ...)` before unlocking. The GetCatalog caller copies raw response bytes into a global buffer and submits the associated work item; a successful queue submission is treated as success, while a failed submission returns `0x5005`. The actual asynchronous catalog parser/validator that consumes this queued work item is not identified by this helper; catalog schema validation remains unresolved.

**GetCatalog raw-response handoff record (Run #74 artifact 17362865488):** The caller stores the copied response pointer and byte length in a static work-item record, then submits that work item to the async queue. The queue and work-item storage addresses differ by payload:

| Field | e161 | e173 |
|---|---:|---:|
| Queue object | 0x03eec238 | 0x03f17930 |
| Work-item base | 0x03eeb190 | 0x03f16860 |
| Work-item state (+0x08) | 0x03eeb198 | 0x03f16868 |
| Raw response pointer (+0x28) | 0x03eeb1b8 | 0x03f16888 |
| Raw response byte length (+0x30) | 0x03eeb1c0 | 0x03f16890 |
| Adjacent work-item field (+0x34) | 0x03eeb1c4 | 0x03f16894 |

The queue-submit helper links the work item into a doubly linked queue (item links at +0x10/+0x18), assigns its sequence/counter field at +0x0c, sets state +0x08 to 1, clears the low bit in flags at +0x20, increments queue/reference counters, and wakes a futex waiter. It does not parse the pointed-to response bytes. These field offsets and actions match in both builds. Run #76 artifact `17417956463` also decompiles `_INIT_88`: e161 assigns the work-item vptr to address point `0x03275dd0` and calls queue constructor `FUN_02929de0(&DAT_03eec238)`; e173 assigns the work-item vptr to `0x03297f28` and calls `FUN_02947f1c(&DAT_03f17930)`. The initializer sets the work-item state to zero before queue construction. The vptr and queue object are distinct; the virtual slot targets are being exported separately. Run #75 XREFs also identify `GameTransactionSessionMgr::Update` (e161 `0x027b1598`; e173 `0x027cf6b0`) as reading state +0x08. When the queue-enabled guard is clear and the work-item state is neither 1 nor 2, this update calls e161 `FUN_027a0bf8` / e173 `FUN_027bebb4` before applying a session transition. The argument passed is `iVar5`, which this function sets to the return value of `pthread_mutex_unlock(sm_Mutex)` (or zero when the mutex pointer is null); it is not the raw-response pointer or length. These are unresolved session-update helpers, not identified catalog parsers or proven queue consumers. Their bodies and any subsequent callback path remain to be recovered; the actual queue dequeue owner and catalog schema parser are still unknown.

## 7. Response buffering and lifecycle

The shared outer HTTP response reader appends response text at the current datGrowBuffer +0x0c used-size offset, grows the buffer as needed, copies bytes, updates the used size, and writes a NUL terminator when the buffer flag requires it.

The outer CreateTicketSc3 task stores a pointer to a global/static datGrowBuffer in task field +0xe88. e161 has a process/module teardown cleanup path registered through __cxa_atexit; a matching full e173 cleanup body was not recovered. The reset point before each response and the cross-request reuse semantics remain unresolved. A replacement server must not infer that response fragments are concatenated across requests.

## 8. Keep these mechanisms separate

1. HTTP method selector +0x4fc — chooses GET/POST/PUT/DELETE/HEAD.
2. Transaction service index +0x7c0 — selects the service-scoped Access Info record.
3. RAGE cloud context / -rosHost — affects cloud URL construction; no direct proof yet that it populates the GameTransactions Access Info host.
4. Launch token GTAV_LAUNCH_TOKEN — serialized as launchToken for CreateTicketSc3.
5. Service ticket buffer — sent as ticket by CreateTicketSc3 and Conductor; refreshed from Result.Ticket by the successful CreateTicketSc3 response callback.
6. Service Access Token — parsed from Route.assignedServer.serviceAccessToken and later used for RSACCESS authorization when the task chooses that path.
7. Session-manager token — stored separately and used for GSTOKEN authorization on tasks whose predicate requests it.

## 9. Implementation baseline for a replacement server

The following is a safe decomposition of the observed contract, not a claim that these endpoints are already implemented:

- **Auth module:** implement `auth.asmx/CreateTicketSc3` as POST form-urlencoded with the six observed fields in order. Retain `launchToken`, `email`, and service `ticket` as independent values. Return a `Result` object containing at least `Ticket`, `SecsUntilExpiration`, `PlayerAccountId`, and `SessionKey`; include the `Services.Hosts` route map consumed by the client. Also implement the distinct nested `CreateScAuthToken` operation: select `auth.asmx/CreateScAuthToken` or `socialclub.asmx/CreateScAuthToken` according to the engine selector, accept `ticket`, `audience=Game`, `ttlminutes=43200`, and empty `userdata`, then return a top-level `Result` string. Do not substitute this string for the CreateTicketSc3 `Result.Ticket`.
- **Conductor module:** accept the route identity components, resolve them against the `Services.Hosts` table returned by CreateTicketSc3 (`ep` wildcard pattern -> `h` host), and return either an `assignedServer` result or a recognized `Delay` result. Maintain separate per-service host, port, id, and access-token fields.
- **GameTransactions module:** support the observed method selector set and service-scoped Access Info lookup. Implement the two Authorization schemes as separate paths; do not force all tasks to RSACCESS.
- **State store:** represent Access Info as a service-indexed record with host/url, id, port, service token, and readiness state. The current four transaction classes use index 0.
- **Compatibility tests:** create request/response fixtures from confirmed field names and status branches only. Keep unknown payload bytes, additional form fields, untraced operations, and live error behavior as explicit TODOs until evidence is recovered.

## 10. Highest-priority unresolved items

1. Recover the full CreateTicketSc3 base URL and any headers beyond Content-Type.
2. Confirm whether any other body fields are appended after the explicit Conductor ticket field; the per-service owner currently shows only ticket.
3. Resolve response-buffer reset/reuse and e173 teardown behavior.
4. Recover the business meaning of the first two Conductor route-identity components and the semantics of each Services.Hosts entry.
5. Recover the concrete GameTransactions endpoint paths, HTTP verbs, per-task token predicate target at vtable offset `+0x110`, serializer implementations / field names, and full response schemas. Current caller evidence only identifies the internal RsonWriter source objects for HeartBeat, SessionRestart and GetBalance; it does not establish their wire format.
6. Complete the optional/nested CreateTicketSc3 response schema and obtain live request/response samples before treating the static parser as a complete server specification.
7. Confirm the first-run ticket state; the client explicitly sends an empty ticket when the per-service availability flag is clear.



## 11. Core Protocol client architecture and implementation boundary

This section defines a client-side implementation architecture from the recovered native behavior. It is not a replacement-server specification and does not claim that unresolved transport bytes or runtime credentials are known.

### 11.1 Module boundaries

1. **Transaction descriptor layer** — declares endpoint, method selector, service index, Authorization policy, Content-Type policy, serializer, and response handler. Keep task-specific decisions in descriptors; do not infer them from endpoint names. Confirmed examples: HeartBeat = POST/GSTOKEN, GetCatalog = GET/RSACCESS, SessionRestart = POST/RSACCESS, GetBalance = POST/GSTOKEN on the normal non-guarded path.
2. **Request model / URL composer** — composes scheme, host, path, and optional port as separate values. The generic compositor supports `http`/`https`; GameTransactions path template is `<rlTitleId-prefix>/<rlTitleId-version>/GamePlayServices/GameTransactions.asmx/<endpoint>`. The concrete prefix/version and runtime host/token values must remain configuration/runtime inputs.
3. **Header composer** — owns case-insensitive duplicate-name suppression and emits `name: value\\r\\n`. Preserve the distinction between configured headers and the final serialized HTTP/1.1 preamble. The request-state-6 builder is the component that emits the request line, Host, optional Range, transfer framing, User-Agent, custom headers, and final CRLF.
4. **Body codec interface** — separate codecs by call path. `RsonWriter` is the GameTransactions serializer source; the recovered HeartBeat, SessionRestart and GetBalance manager paths select JSON-shaped member framing. Exact string escaping and complete final body bytes remain unproven. The named form-field encoder (`name=value`, space as `+`, other bytes percent-encoded with lowercase hex) is a distinct path and must not be reused for Rson bodies.
5. **Body segment queue** — accepts serialized body bytes and preserves segment boundaries. Native Configure appends Rson output into growable segments, splitting when used length reaches `0xcc`; HTTP preamble and body segments are dispatched as separate asynchronous writes. In chunked mode the `%x\\r\\n` prefix uses the segment's used byte length, followed by a separate CRLF. On the final-segment path the empty buffer is permitted and emits `0\\r\\n\\r\\n` when request field `+0x668 == 1`; this behavior is proven for both e161 and e173. The full body content and runtime selection of chunked mode still require fixtures.
6. **Transport interface** — exposes connect, async write, async read, cancellation, and completion. Plain transport uses nonblocking IPv4 TCP and `sendto`/`recvfrom` on a connected socket. TLS transport uses the recovered custom record feed/prepare/flush and read-decode pipeline; its flush callback is copied from context `+0xb8` to connection `+0x58`. Do not substitute a generic TLS library's wire behavior until differential tests establish equivalence.
7. **Response pipeline** — first buffers response bytes and parses HTTP status/headers/transfer framing; then routes the response body to the task-specific parser. Base GameTransactions response parsing requires `Status`, and non-success requires `ResponseCode`; HeartBeat reads `timeIntervalSec`, GetBalance optionally reads `playerBalance`/`inventoryItems`, and GetCatalog has a distinct `Error`/raw-buffer validation path.
8. **Session and Access Info state** — keep service-indexed host, port, id, service token, readiness state, and session token as separate fields. `RSACCESS` and `GSTOKEN` are distinct policies. Do not merge them into one generic token field.

### 11.2 Suggested internal contracts

- `TransactionDescriptor`: `endpoint`, `method`, `serviceIndex`, `authorizationPolicy`, `contentTypePolicy`, `serializeRequest(state)`, `parseResponse(status, headers, body, sessionState)`.
- `Request`: `scheme`, `host`, `port`, `path`, `headers`, `bodySegments`, `transferMode`, `timeout`.
- `BodyCodec`: `encode(model) -> bytes`; concrete implementations are `RsonBodyCodec` and `FormFieldBodyCodec`, with no implicit cross-fallback.
- `Transport`: `connect(endpoint)`, `write(bytes)`, `read(maxBytes)`, `cancel(operationId)`; completion/error callbacks must preserve partial-write offsets and retry/backpressure states.
- `Response`: `httpStatus`, normalized headers, transfer-decoded body bytes, and parser result. Keep HTTP transport errors distinct from GameTransactions `Status`/`ResponseCode` errors.

### 11.3 Implementation order and acceptance gates

1. Implement pure request-model and URL/header composition tests using only confirmed literals/templates; no network dependency.
2. Implement Rson and form-field codecs as separate modules. Add golden tests only for byte sequences directly supported by recovered helper behavior; mark string escaping and final GameTransactions wire bytes as unresolved fixtures.
3. Implement transaction descriptors and response parsers from confirmed task-specific mappings. Include early Authorization guard as an explicit runtime branch.
4. Implement body-segment scheduling and async transport abstractions. Validate partial writes, cancellation, ordering, and backpressure independently of TLS.
5. Implement plain TCP transport and compare request/response traces against the native client.
6. Implement TLS compatibility only after capturing reference traffic. The callback targets are now identified as connected-socket / explicit-address `sendto()` wrappers, but verify record framing, handshake, negative-return/retry semantics, and close behavior before claiming compatibility.
7. Run differential tests across both e161 and e173 profiles. A module is compatible only when method, URL, headers, body bytes, response handling, and error behavior match observed fixtures.

### 11.4 Explicitly unresolved; do not guess

- Captured native TLS reference traffic, full record/handshake/close behavior, and the complete upper-layer handling of callback negative-return sentinels. The callback targets and their `sendto()` semantics are now recovered; the alternate sockaddr tuple's producer is not.
- Concrete `rlTitleId` prefix/version values and runtime host/port/token values.
- Exact final Rson string escaping and full GameTransactions body bytes.
- Runtime proof/fixtures for when the request builder selects chunked transfer framing (the segment-length prefix and zero-length terminal chunk on its final-segment path are recovered).
- Symbolic names/server-side meanings for the 31 mapped ResponseCode hashes, full GetCatalog validator semantics, complete endpoint response schemas, and live error/retry policy.
- Whether the engine-specific TLS profile immediate words identify protocol versions; no version label is assigned here.

The architecture above is sufficient to begin modular client implementation and unit testing, but it is not sufficient to claim drop-in wire compatibility. The compatibility gate is differential evidence, not completion of the module skeleton.
## 12. Evidence provenance

- **LauncherV2 identity / payloads:** Analyze Single APK Run #29 (49731474249); V2 SHA-256 and e161/e173 payload provenance recorded in HANDOFF.txt.
- **CreateTicketSc3 request fields and POST/form config:** Run #45 (50350938989), artifact 17252381225; e161 slot 24/25/26 at FUN_02d848a8 / FUN_02dcce14 / FUN_02d85a1c and e173 at FUN_02da56c4 / FUN_02deeba8 / FUN_02da6838.
- **CreateTicketSc3 response fields, ticket writer, and server-supplied Services.Hosts:** Run #45 (50350938989), artifact 17252381225; see e161/e173 ros-access-info-vtable-functions.c and ros-host-result-functions.c.
- **Access Info response fields and task vtables:** Runs #20–#21; see §§11–12.
- **Conductor Route identity / response parser / host selection:** Run #39 (50248426331), artifact 17204393953; see §14.40.
- **Conductor POST, form Content-Type and ticket body field:** Run #44 (50305823516), artifact 17231207863; see §14.42. **Conductor / CreateTicketSc3 / CreateScAuthToken form-encoding mode:** Run #48 (50359248120), artifact `17255866979`; see e161/e173 `ros-host-result-functions.c` builder/base constructors and `ros-access-info-vtable-functions.c` credential task creation callsites. **CreateScAuthToken URL assembly:** same artifact, e173 `ros-access-info-vtable-functions.c` around lines 3812–3829.
- **HeartBeat + four transaction service-index mapping + internal RsonWriter caller objects:** Run #45 (50350938989), artifact 17252381225; see §14.43 and `ros-transaction-task-owner-functions.c` (e161/e173). **GameTransactions endpoint/response/serializer bodies, concrete token-pointer reads and `GetHttpVerb()` return:** Run #51 (`50366156866`), artifact `17258747362`; see e161/e173 `ros-transaction-specific-functions.c`, `ros-access-info-functions.c`, and `ros-service-index-vtable-context.tsv`.
- **HTTP method table and request field helpers:** Run #38 (50242421832), artifact 17202358213; see §§14.37–14.39.
- **Generic GameTransactions HTTP request serialization, async dispatch, manager queue insertion, and release:** Runs #58 (`50423831387`), artifact `17283671031`; #59 (`50466279006`), artifact `17301352477`; and #60 (`50499089418`), artifact `17314157533`. See e161 `FUN_02cff1c4` / `FUN_02d0239c` / `FUN_02d21650` / `FUN_02cfbc9c` and e173 `FUN_02d1ffe0` / `FUN_02d231b8` / `FUN_02d4246c` / `FUN_02d1cab8` in `ros-http-task-base-vtable-functions.c`, plus the state-4 helpers described in §6.6. The state-6 helper serializes the HTTP/1.1 request line and headers; Run #59 shows dispatch constructing an asynchronous operation; Run #60 confirms insertion into `rage::netTcp::sm_PendingOpList` and worker notification. The worker consumer and plain/TLS socket-write paths are recovered in §6.6; exact final wire-body bytes remain unproven.


- **TLS context callback source and Core Protocol architecture:** Run #69 (`50602090750`), artifact `17355519916`, decompiles e161 `FUN_02e7f000` / `FUN_02e7f44c` and e173 `FUN_02ea10b8` / `FUN_02ea1504`; see §6.6 for callback selection and context-to-connection transfer. **TLS callback target pointers and socket-I/O semantics:** Run #70 (`50604653506`), artifact `17357344230`, resolves and decompiles the four e161/e173 callback functions; see §6.6. **Exporter regression test:** Tests #446 (`50604613192`) passed before Run #70 was dispatched.
- **Chunk segment length and terminal chunk:** Run #71 (`50611037545`), artifact `17360412531`, exports instruction ranges for the e161/e173 body dispatchers; see §6.6 for the `%x` argument, final-flag and zero-length final segment proof. **Rson string-helper / variadic wrapper instruction trace:** Run #72 (`50612859343`), artifact `17360902885`, exports both string helper and formatter wrapper instruction ranges; see §6.6 for two-stage format construction and ARM64 vararg register-save/`va_list` setup. **Lower formatter cores and GetCatalog async queue-submit helpers:** Run #73 (`50614075187`), artifact `17361995198`, decompiles e161 `vformatf_n` at `0x0291c00c`, e173 at `0x0293a148`, and catalog queue-submit helpers e161 `FUN_0292868c` / e173 `FUN_029467c8`; see §§6.6 and 7 for the recovered formatter and GetCatalog caller semantics. Run #74 (50616562715) completed successfully on source commit 683960d and produced artifact 17362865488; its mapper and raw-hash recovery findings are documented in §6.6. See §11 for the modular client architecture and compatibility gates.


### Run #78 — catalog worker and title input builder

Artifact `17418948545` identifies work-item vtable slot 2 (+0x10) as e161 `FUN_027a3708` / e173 `FUN_027c16c4`. Both read the buffer pointer at +0x28 and lengths at +0x30/+0x38, invoke zlib decoding and Rson reader helpers, and look up `version`, `catalogCrc` and `netCatalog`. This is the worker-side catalog processing entry, not a complete schema or proof of all validation/error semantics. The session update helper e161 `FUN_027a0bf8` / e173 `FUN_027bebb4` instead checks session state and a flag, increments a counter and may set state 3; otherwise it clears the flag/counter. It is not the catalog parser.

The title input builder e161 `FUN_02d8cc70` / e173 `FUN_02dada8c` has a special `lanoire` branch: it copies the input string into the first 16-byte field (up to 15 characters plus NUL), and assigns argument 4 to +0x10, argument 3 to +0x14, argument 6 to +0x60 and argument 7 to +0x68. Other inputs follow a separate branch involving the string at +0x6c and a search for `A`. Runtime caller values and actual title/version remain unresolved; the special branch is not necessarily taken. No native response fixture was obtained.
