# GWSC Launcher V3 — HTTP Protocol Supplement

**Scope:** Static protocol evidence from launcherV3.apk in release Input_APK, as a supplement to the V2 protocol reconstruction. This document does not replace GWSC-LAUNCHERV2-PROTOCOL.md and does not claim V3/V2 wire compatibility.

## 1. Source and analysis provenance

- Source: release asset Input_APK/launcherV3.apk.
- SHA-256: 913f56e3fe0b5f45d5e890fef6fb0d1fa0b2f844369e9795b23e097ab467304d.
- Package: com.rockstarport.gtav; one DEX file (DEX 039), 212 classes.
- Analyze Single run #31: 50769352654, completed successfully.
- Artifacts: AnalysisReport 17423759203; JADX-Java-Source 17423727777; ModifiedProject 17423789166; CleanSourceProject 17424326218.
- Native libraries: libgtacompat.so 867,408 bytes, SHA-256 cf97f498234e4f267d40d0a62ec19a799e4a1fc4a6aba9f8df05dc5012b656d5, 61 JNI exports; libgta5.so 57,665,344 bytes, SHA-256 71a2f6a0645e012fef040257aa88397624c5a303aff5012c82cbb9a4af9ce770, stripped, one dynamic export and 627 dynamic imports.
- The native string inventory counted 144,837 strings in libgta5.so, but the current exporter retained only the first 25,000. The complete 3,184 strings from libgtacompat.so were retained. Negative search results from the truncated libgta5.so inventory are not proof that a string is absent from the binary.
- Static analysis only. No device execution, packet capture or live request/response fixture was obtained.

## 2. V3 Android launcher license/config HTTP

Evidence: JADX sources/com/macport/gtav/KeyGateOverlay.java; native declarations and call sites are in the same file. The actual endpoint and payload work is delegated into JNI functions in libgtacompat.so.

### 2.1 Request construction

- Transport: Java HttpURLConnection from new URL(...).openConnection().
- httpGet(url, timeout): method GET, caches disabled, connect/read timeout both set to the supplied timeout; response body is read as UTF-8.
- httpPostJson(url, json, timeout): method POST, caches disabled, output enabled, connect/read timeout both set to the supplied timeout; sends json.getBytes(UTF_8); header Content-Type: application/json; response is decoded as UTF-8.
- No explicit Authorization header or custom token header is set by this Java POST wrapper. The body returned by nativeBuildPayload is carried as the POST entity with Content-Type: application/json, but the JNI body builder constructs an encrypted/encoded payload rather than a plain JSON object.
- Config bootstrap: GET nativeKeyEndpoint(0) with a 12,000 ms timeout, then call nativeSyncSurface(response).
- License/resume verification: POST to nativeKeyEndpoint(3) with nativeBuildPayload(0, "", ""); observed timeout values are 25,000 ms on initial bootstrap and 15,000 ms on resume.
- User-entered key: POST to endpoint index 3 with nativeBuildPayload(1, key, ""), 25,000 ms.
- Unregistered-device flow: POST to endpoint index 3 with nativeBuildPayload(2, "", timestamp), 15,000 ms.
- nativeProcessResponse(response, mode) produces a tab-delimited result consumed by Java. The Java handler treats field 1 equal to 1 as success; additional fields provide message/account display text. In the unregistered flow, mode 1 result starting with 4 followed by a tab triggers a notification path.

### 2.2 Native boundary and unresolved fields

JNI functions exported from libgtacompat.so include:
- KeyGateOverlay.nativeKeyInit
- KeyGateOverlay.nativeKeyEndpoint
- KeyGateOverlay.nativeSyncSurface
- KeyGateOverlay.nativeBuildPayload
- KeyGateOverlay.nativeProcessResponse
- KeyGateOverlay.nativeCheckKillswitch, nativeCheckBypass, nativeCheckBlacklist, nativeCheckSavedLicense, nativeGateAllowed, nativeNeedsResumeVerify.

Java invokes nativeKeyInit(filesDir, applicationContext) when constructing the gate UI. URL indices directly confirmed by call sites:
- index 0: configuration/bootstrap GET URL;
- index 3: license-verification POST URL;
- index 19: Cloud Save base URL (see §3);
- index 5: Telegram bot token, index 6/7: notification destinations, as inferred from the notification call sites. These are configuration values, not published URL literals.

The static URLs have now been decoded from libgtacompat.so: endpoint index 0 is `https://raw.githubusercontent.com/maphin85/ACP/refs/heads/main/GTAVO_ANDROID_CFG_3.txt`; endpoint index 3 is `https://lukgame.store/public/GTAVO.php`. They are stored as XOR-obfuscated byte arrays, not plaintext strings. Endpoint index 19 remains a mutable/config-populated global string used for Cloud Save.

## 3. V3 Cloud Save HTTP API

Evidence: JADX sources/com/macport/gtav/CloudSyncManager.java.

### 3.1 Generic request transport

- Base URL: KeyGateOverlay.getCloudUrl(), which returns nativeKeyEndpoint(19) trimmed of trailing slashes.
- URL: base URL concatenated with the path.
- Transport: Java HttpURLConnection; caller supplies method, path, optional bearer token, optional content type, optional byte body and timeout.
- Headers: optional Content-Type; optional Authorization: Bearer <token>.
- When a body exists: setDoOutput(true), setFixedLengthStreamingMode(body.length), write exact byte array.
- Both connect and read timeout are set to the method's timeout.
- The response code determines whether the input stream or error stream is read. Response accumulation is capped at 12,582,912 bytes (12 MiB); exceptions are represented as code 0.
- Session values are stored in SharedPreferences gtav_cloud_sync, keys username and token.

### 3.2 Paths and observed methods

| Method | Path | Body/content type | Observed result handling |
|---|---|---|---|
| GET | /api/cloud/list | none | JSON ok, files[]; 401 clears local session |
| GET | /api/cloud/get?path=... | none | Binary file download; path URL-encoded, slash escapes restored |
| POST | /api/cloud/put?path=... | application/octet-stream | Upload binary save file; success on HTTP 200 |
| POST | /api/cloud/login | JSON | On HTTP 200 and ok=true, save returned username/token |
| POST | /api/cloud/register | JSON | Adds security question and answer to auth payload |
| POST | /api/cloud/logout | no body | Sends logout request |
| POST | /api/cloud/change-security | JSON | Fields: current_password, old_answer, new_question, new_answer |
| GET | /api/cloud/security-question?username=... | none | Reads JSON question |
| POST | /api/cloud/reset-password | JSON | Fields: username, sec_answer, new_password |

Login/register JSON fields: username, password, device (literal Android), device_id, device_sig; registration also sends sec_question and sec_answer. Successful login/register response is expected to contain ok=true, username, and token.

### 3.3 Cloud save binary envelope

- Upload and download paths accept data whose first five bytes are GPSV 0x02 (ASCII GPSV then version byte 2).
- Minimum accepted file length is 56 bytes; upload code considers local files from 56 bytes through 524,288 bytes.
- Download writes a temporary file then renames it into place; the server-provided updated_at is applied to file mtime.
- The envelope magic/version is confirmed, but field layout, encryption/compression, integrity protection and the remainder of the binary schema are unresolved.

This Cloud Save service is a custom Android-launcher API. It is not the Rockstar RAGE GameTransactions protocol described in V2.

## 4. V3 Rockstar RAGE GameTransactions stack

Evidence: strings in AnalysisReport.zip/native/strings/lib__arm64-v8a__libgta5.so.part01.txt through part07.txt, especially the captured hits in parts 1–7.

The V3 libgta5.so contains native engine markers:
- GameTransactionHttpTask::Configure(localGamerIndex, challengeResponseInfo, wr, outTelemetryNonce)
- HeartbeatGameTransactionHttpTask, HeartBeatGameTransactionHttpTask::CheckFailure
- GetBalanceGameTransactionHttpTask
- SessionRestartGameTransactionHttpTask, SessionStartGameTransactionHttpTask::ProcessSuccess
- GetCatalogVersionHttpTask::ProcessResponseCatalogInfo()
- buy/sell, unlock, limited-service and contraband transaction tasks
- netGameTransactionHostName, netGameTransactionsNoToken
- ApplyServiceTokenHeader(localGamerIndex)
- m_HttpRequest.AddRequestHeaderValue("Authorization", authToken.c_str(), authToken.length())
- generic HTTP request diagnostics for Content-Length, CRLF header assembly, transfer-encoding handling, redirect limits and terminal chunk send state
- Rson-related markers including GameTransactionBaseHttpTask RsonWriter::End, plus transaction nonce/catalog/player-balance strings.

This is strong evidence that the V3 native engine retains a Rockstar RAGE GameTransaction HTTP subsystem. It is separate from the Java Cloud Save and KeyGate APIs. The native string evidence does not by itself establish the exact request path, token scheme, Rson field syntax, HTTP framing or response parser behavior.

## 5. Comparison with the V2 protocol reconstruction

| Surface | V2 verified protocol evidence | V3 evidence | Compatibility conclusion |
|---|---|---|---|
| Android KeyGate/license API | Not part of the V2 ROS/GameTransactions scope investigated so far | Separate Java GET/JSON POST layer with JNI-provided URLs and payload/response helpers | Separate V3 launcher feature; do not conflate with ROS |
| Cloud Save | Not part of the V2 ROS/GameTransactions path | Java Cloud Save REST-style API with Bearer token, JSON and GPSV v2 binary files | Separate V3 launcher API |
| Rockstar GameTransactions | Explicit task endpoints under GamePlayServices/GameTransactions.asmx, task-specific HTTP verbs, RSACCESS/GSTOKEN authorization, Rson writer, body segmentation and chunk framing verified from V2 e161/e173 | Equivalent family of native RAGE transaction task names and HTTP/auth/Rson/chunk markers in V3 libgta5.so | Same subsystem family is present; exact path, auth mapping and byte-level wire equivalence are not yet proven |

No matching GamePlayServices, GameTransactions.asmx, UpdateData, RSACCESS or GSTOKEN literals were found in the currently captured V3 string files. Because the V3 engine inventory was truncated at 25,000 of 144,837 strings, these zero-hit searches are inconclusive and must not be treated as proof that the strings or behaviors are absent.

## 6. Next evidence required

1. Review Ghidra decompilation of V3 libgtacompat.so JNI functions to resolve KeyGate URL index mapping, payload builder and response parser.
2. If exact Rockstar wire compatibility must be decided, decompile targeted V3 libgta5.so GameTransaction functions and compare request path/auth/body/framing call paths against V2. The V3 engine is a stripped 57.7 MB binary; this is a separate, heavier target from the small JNI bridge.
3. Obtain a native request/response fixture or controlled runtime capture before claiming full byte-for-byte compatibility.

**Status:** V3 Android Java HTTP paths are statically recovered to the method/header/path layer. The native KeyGate payload/config layer and exact V3-versus-V2 GameTransactions wire equivalence remain unresolved. No V2 implementation was changed.
