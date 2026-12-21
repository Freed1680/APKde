# GWSC Launcher V3 — HTTP Protocol Supplement

**Scope:** Static protocol evidence from launcherV3.apk in release Input_APK, as a supplement to the V2 protocol reconstruction. This document does not replace GWSC-LAUNCHERV2-PROTOCOL.md and does not claim V3/V2 wire compatibility.

## 1. Source and analysis provenance

- Source: release asset Input_APK/launcherV3.apk.
- SHA-256: 913f56e3fe0b5f45d5e890fef6fb0d1fa0b2f844369e9795b23e097ab467304d.
- Package: com.rockstarport.gtav; one DEX file (DEX 039), 212 classes.
- Analyze Single run #31: 50769352654, completed successfully.
- Artifacts: AnalysisReport 17423759203; JADX-Java-Source 17423727777; ModifiedProject 17423789166; CleanSourceProject 17424326218. Ghidra 12.2 JNI export Run #2 (50772921444), artifact 17425117625 (2,240 decompiled functions, zero decompile failures); focused function extraction Run #3 (50774224340), artifact 17426431948 (34 requested targets extracted); endpoint/config decoder Run #6 (50779564076), artifact 17426954518 (URL, status and config-key assertions passed); targeted V3 GameTransaction export Run #1 (50775882317), artifact 17428251224 (144,837 strings recovered, 211 protocol hits, 66 xref-owner functions decompiled, zero failures).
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

### 2.2 Native boundary and endpoint map

JNI functions exported from libgtacompat.so include:
- KeyGateOverlay.nativeKeyInit
- KeyGateOverlay.nativeKeyEndpoint
- KeyGateOverlay.nativeSyncSurface
- KeyGateOverlay.nativeBuildPayload
- KeyGateOverlay.nativeProcessResponse
- KeyGateOverlay.nativeCheckKillswitch, nativeCheckBypass, nativeCheckBlacklist, nativeCheckSavedLicense, nativeGateAllowed, nativeNeedsResumeVerify.

Java invokes nativeKeyInit(filesDir, applicationContext) when constructing the gate UI. Endpoint/config indices confirmed by Java call sites and the native switch:
- index 0: configuration/bootstrap GET URL;
- index 3: license-verification POST URL;
- index 4: Telegram URL, configured by GPC1 JSON key `telegram_url`;
- index 19: Cloud Save base URL, configured by GPC1 JSON key `cloud_url` (see §3);
- index 20: Cloud Offline display message, configured by `cloud_offline_message`;
- index 5: Telegram bot token, index 6/7: notification destinations, as inferred from notification call sites.

The static URLs have now been decoded from libgtacompat.so: endpoint index 0 is `https://raw.githubusercontent.com/maphin85/ACP/refs/heads/main/GTAVO_ANDROID_CFG_3.txt`; endpoint index 3 is `https://lukgame.store/public/GTAVO.php`. They are stored as XOR-obfuscated byte arrays, not plaintext strings. Endpoint index 19 remains a mutable/config-populated global string used for Cloud Save.

### 2.3 Native payload, response and config envelopes

Evidence: Ghidra 12.2 decompilation of V3 `libgtacompat.so`, Run #2 (`50772921444`), artifact `17425117625`; focused function extraction Run #3 (`50774224340`), artifact `17426431948`; endpoint decode Run #2 (`50774808473`), artifact `17425929602`.

**Request payload builder (`nativeBuildPayload`, `0x00152b88`)**
- Mode 1 normalizes the entered key through `FUN_00151dc8`, saves it in a native global, and starts the plaintext with `modkey=` followed by the normalized key and device/visitor material. Mode 0 uses the previously saved native key and the same visitor/device material. Other modes start with `visitorid=` and append the visitor ID plus caller-supplied text (used by the unregistered-device flow for a timestamp).
- It generates a 16-byte random salt, a 16-byte random IV and an additional 12-byte random value. A fixed 10-byte native passphrase and the random salt feed PBKDF2-HMAC-SHA256 (10,000 iterations), deriving 32 bytes for AES-256-CBC. The encryption helper adds PKCS#7 padding, including a full 16-byte block when plaintext is already block-aligned.
- The return string is assembled from encoded ciphertext/IV/random/salt components. The response parser uses Base64 for its `d`/`iv`/`s` fields, but that alone does not prove the outbound component encoding is identical. The exact separators/order and timestamp placement in the final request string are not fully resolved from current pseudocode, so do not assume it is a JSON object merely because the Java wrapper sets `application/json`.
- `nativeKeyInit` collects application metadata and device identity inputs including Android ID and a MediaDrm `deviceUniqueId`. The visitor ID itself is not derived from these device identifiers: `FUN_0014eb3c` loads a persisted `/.gs_uid` text file, or creates a random 16-byte UUID v4 (RFC 4122 version/variant bits set), formats it as uppercase `8-4-4-4-12` hexadecimal and saves it to that file. The UUID is then reused as the visitor ID. Exact request plaintext concatenation and final encoded component separators/order remain partly unresolved.

**Response parser (`nativeProcessResponse`, `0x00153424`)**
- The outer server response is JSON with string members `d`, `iv` and `s`. The JNI code Base64-decodes these values, requires the decoded IV to be exactly 16 bytes, derives a 32-byte AES key with the same 10,000-iteration PBKDF2-HMAC-SHA256 construction using `s` as salt, then AES-256-CBC-decrypts `d` with `iv` and validates PKCS#7 padding.
- The decrypted content is parsed for `status`; mode 0 additionally reads `message`, `expires` and `game`. The accepted status literal is statically decoded from the ELF constant bytes as **`secretsuccess`** (13 ASCII bytes; hex `73656372657473756363657373`). On success the native code persists the encrypted license state to app-private `/.gs_seal` and returns a tab-delimited success result whose first field is `1` to Java. Missing/invalid input and decryption failure return tab-delimited error code `3` messages.

**License cache (`/.gs_seal`)**
- After a successful license response, `nativeProcessResponse` generates a fresh salt16 and IV16, derives 64 bytes with PBKDF2-HMAC-SHA256 (10,000 iterations) from the license-cache passphrase and salt, encrypts the accepted license payload with AES-CBC/PKCS#7, computes HMAC-SHA256 over `salt16 || iv16 || ciphertext`, and writes the file in this exact order: `salt16 || iv16 || HMAC32 || ciphertext`.
- `key_gate_helper.c` independently confirms the load path: read the first 16-byte salt and next 16-byte IV, recompute/compare the 32-byte HMAC against the stored bytes at offset `0x20`, then decrypt ciphertext beginning at offset `0x40`. This file is the saved license-state cache, not the remote config cache.

**Config bootstrap (`nativeSyncSurface`, `0x0014fa54`)**
- The GET response is Base64-decoded to a binary envelope. The envelope must begin `GPC1`, have at least `0x54` bytes, contain a 16-byte-aligned ciphertext length after its `0x44`-byte header, and is rejected otherwise.
- Header layout confirmed by access offsets: `0x00..0x03` magic `GPC1`; `0x04..0x13` 16-byte salt; `0x14..0x23` 16-byte IV; `0x24..0x43` 32-byte HMAC; `0x44..end` AES ciphertext.
- The code derives 64 bytes via PBKDF2-HMAC-SHA256 (10,000 iterations) from a fixed 15-byte native passphrase and the header salt. It calculates HMAC-SHA256 over header bytes `0x00..0x23` concatenated with the ciphertext, compares against the 32-byte MAC at `0x24`, then AES-CBC-decrypts the ciphertext using the header IV and PKCS#7 padding. The KDF output supplies the encryption/MAC key material; exact half-to-purpose mapping is not claimed here.
- Six obfuscated JSON field names were recovered from the ELF constant arrays and their parser outputs mapped through the later global assignments in `nativeSyncSurface`:

  | JSON key | Runtime global |
  |---|---|
  | `update_message` | `DAT_002200c0` |
  | `donate_button_label` | `DAT_002200f0` |
  | `donate_message` | `DAT_00220108` |
  | `menu_locked_message` | `DAT_00220120` |
  | `vip_blocked_message` | `DAT_00220138` |
  | `cloud_offline_message` | `DAT_00220168` |

- The Cloud URL is a separate parsed setting stored in `DAT_00220150`; Java `getCloudUrl()` calls `nativeKeyEndpoint(19)`, and native switch case 0x13 returns that global. Its JSON key reconstructs from the native inline string object at Ghidra VA `0x00121b60` as `cloud_url` (hex `636c6f75645f75726c`). `cloud_offline_message` is stored at `DAT_00220168` and returned by `nativeKeyEndpoint(20)`, matching Java `getCloudOfflineMessage()`. The Telegram URL is stored at `DAT_002200d8`, returned by endpoint index 4, and its inline JSON key reconstructs to `telegram_url` (hex `74656c656772616d5f75726c`). Parsed config is also passed to `compat_PolicySetTpConfigRaw`. The decompiled `nativeSyncSurface` path contains no write to `.gs_seal`; that file is created by the separate successful-license path above. No live config response was obtained, so actual values and the complete config schema remain unknown.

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

1. Remaining KeyGate unknowns are the exact final request-string component separators/order and timestamp placement, precise plaintext field concatenation/normalization, and decrypted live config field values. Visitor ID is confirmed as a persisted random UUID v4; success status is confirmed as `secretsuccess`. No request/response fixture was obtained.
2. A targeted Ghidra export for V3 libgta5.so has been dispatched as Run #1 (50775882317). It scans the complete ELF string inventory and decompiles functions referencing transaction/auth/HTTP/Rson markers. At the time of this update it is still in progress with no artifact available. Once its evidence is available, compare request path/auth/body/framing call paths against V2. The V3 engine is a stripped 57.7 MB binary.
3. Obtain a native request/response fixture or controlled runtime capture before claiming full byte-for-byte compatibility.

**Status:** V3 KeyGate URLs, visitor UUID policy, accepted `secretsuccess` status, GPC1 config envelope and `.gs_seal` license-cache envelope are statically recovered; Cloud Save paths and body/header behavior are recovered from Java. Exact final KeyGate request-string layout and live config values remain partly unresolved. The V3 Rockstar GameTransactions subsystem is confirmed present, but its targeted native function comparison is still running; exact V2/V3 wire equivalence remains unproven. No V2 implementation was changed.
