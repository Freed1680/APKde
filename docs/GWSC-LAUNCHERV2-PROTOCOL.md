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

The serializer uses a RAGE RsonWriter. This proves the native structured serialization path, but it does not by itself establish the exact HTTP payload bytes or whether the on-wire representation is JSON, form data, or another RSON transport encoding.

### 3.2 Important credential distinction

The launchToken field and the per-service ticket field are distinct values with separate source paths. The launch token is copied directly from GTAV_LAUNCH_TOKEN; the writer/population path for the service-indexed ticket buffer remains unresolved. Do not substitute one for the other.

### 3.3 Still unknown

The complete base URL, HTTP verb, required headers, exact wire encoding, server response schema, and whether this operation is the writer of the per-service ticket buffer are not yet proven.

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

The per-service host selector performs a wildcard match of the candidate identity against the Services.ep pattern table. When a pattern matches, it returns the corresponding Services.h host entry.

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

### 4.4 Ticket value encoding limit

The shared request-builder value helper has conditional behavior:

- If request-builder mode bit3 is set: spaces become +; ASCII letters, digits, ., _, ~, and - pass unchanged; other bytes are percent-escaped as %hh using lowercase hexadecimal.
- If bit3 is clear: the value is appended raw.

The code path that sets/initializes bit3 for this Conductor task is not yet established. The form Content-Type alone is not sufficient evidence that the ticket bytes are percent-encoded. Treat the final ticket transformation as unresolved until the mode state is traced or a live request is captured.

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

The client checks that the relevant Access Info state is ready (state value 3) and that required host/token fields are non-empty. Do not assume every transaction uses the same Authorization scheme; the task's virtual predicate determines it.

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

The method selector is stored at request field +0x4fc. It is distinct from the transaction service index at +0x7c0.

The base transaction ContentType() virtual returns the literal Content-Type: application/text followed by CRLF in the inspected native method. Its final placement/usage in every outgoing GameTransactions request has not been fully traced; do not apply the Conductor form Content-Type to all GameTransactions calls.

## 7. Response buffering and lifecycle

The shared outer HTTP response reader appends response text at the current datGrowBuffer +0x0c used-size offset, grows the buffer as needed, copies bytes, updates the used size, and writes a NUL terminator when the buffer flag requires it.

The outer CreateTicketSc3 task stores a pointer to a global/static datGrowBuffer in task field +0xe88. e161 has a process/module teardown cleanup path registered through __cxa_atexit; a matching full e173 cleanup body was not recovered. The reset point before each response and the cross-request reuse semantics remain unresolved. A replacement server must not infer that response fragments are concatenated across requests.

## 8. Keep these mechanisms separate

1. HTTP method selector +0x4fc — chooses GET/POST/PUT/DELETE/HEAD.
2. Transaction service index +0x7c0 — selects the service-scoped Access Info record.
3. RAGE cloud context / -rosHost — affects cloud URL construction; no direct proof yet that it populates the GameTransactions Access Info host.
4. Launch token GTAV_LAUNCH_TOKEN — serialized as launchToken for CreateTicketSc3.
5. Service ticket buffer — separately serialized as ticket by CreateTicketSc3 and by the Conductor route request; its positive writer remains unknown.
6. Service Access Token — parsed from Route.assignedServer.serviceAccessToken and later used for RSACCESS authorization when the task chooses that path.
7. Session-manager token — stored separately and used for GSTOKEN authorization on tasks whose predicate requests it.

## 9. Implementation baseline for a replacement server

The following is a safe decomposition of the observed contract, not a claim that these endpoints are already implemented:

- **Auth module:** model auth.asmx/CreateTicketSc3 separately, retaining launchToken, email, and service ticket as independent inputs. Do not invent a response until its schema is recovered.
- **Conductor module:** accept the route identity components, resolve the category/operation against a Services.ep-equivalent routing table, and return either an assignedServer result or a recognized Delay result. Maintain separate per-service host, port, id, and access-token fields.
- **GameTransactions module:** support the observed method selector set and service-scoped Access Info lookup. Implement the two Authorization schemes as separate paths; do not force all tasks to RSACCESS.
- **State store:** represent Access Info as a service-indexed record with host/url, id, port, service token, and readiness state. The current four transaction classes use index 0.
- **Compatibility tests:** create request/response fixtures from confirmed field names and status branches only. Keep unknown payload bytes, additional form fields, untraced operations, and live error behavior as explicit TODOs until evidence is recovered.

## 10. Highest-priority unresolved items

1. Identify every writer of the per-service ticket buffer and determine how it relates (if at all) to CreateTicketSc3.
2. Recover the request-builder mode-bit3 initialization for Conductor and prove the final ticket value bytes.
3. Check whether any fields are appended after the explicit Conductor ticket field.
4. Recover complete CreateTicketSc3 base URL, verb, headers, wire body, and response schema.
5. Resolve response-buffer reset/reuse and e173 teardown behavior.
6. Recover the semantic mapping of the first two Conductor identity components and the live Services.ep / Services.h configuration.
7. Capture/verify live request and response samples before treating the static client parser as a complete server specification.

## 11. Evidence provenance

- **LauncherV2 identity / payloads:** Analyze Single APK Run #29 (49731474249); V2 SHA-256 and e161/e173 payload provenance recorded in HANDOFF.txt.
- **CreateTicketSc3 and credential fields:** Run #22 (50091835209), artifact 17134696441; see NATIVE-ROS-INVESTIGATION.md §13.
- **Access Info response fields and task vtables:** Runs #20–#21; see §§11–12.
- **Conductor Route identity / response parser / host selection:** Run #39 (50248426331), artifact 17204393953; see §14.40.
- **Conductor POST, form Content-Type and ticket body field:** Run #44 (50305823516), artifact 17231207863; see §14.42.
- **HeartBeat + four transaction service-index mapping:** Run #45 (50350938989), artifact 17252381225; see §14.43.
- **HTTP method table and request field helpers:** Run #38 (50242421832), artifact 17202358213; see §§14.37–14.39.
