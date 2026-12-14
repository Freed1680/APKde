#!/usr/bin/env node
/**
 * Run APKde's REA Android checks through one persistent MCP process.
 * This lets REA's retained JADX provider reuse the admitted APK session
 * between package inspection and class inventory instead of launching a
 * fresh JVM for every CLI command.
 */
import { createRequire } from "node:module";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const reaRoot = resolve(root, "rea-main");
const require = createRequire(resolve(reaRoot, "package.json"));
const { Client } = await import(require.resolve("@modelcontextprotocol/client"));
const { StdioClientTransport } = await import(
  require.resolve("@modelcontextprotocol/client/stdio"),
);

const output = resolve(process.argv[2] ?? "analysis/rea");
const target = resolve(process.argv[3] ?? "");
if (process.argv.length < 4) {
  process.stderr.write("usage: node scripts/rea_android_batch.mjs OUTPUT_DIR APK_PATH\n");
  process.exit(2);
}
await mkdir(output, { recursive: true });

const childEnvironment = {};
for (const key of [
  "PATH",
  "HOME",
  "TMPDIR",
  "LANG",
  "LC_ALL",
  "JAVA_HOME",
  "REA_JADX_MCP_JAR",
  "REA_APKTOOL_COMMAND",
  "APKTOOL_JAR",
]) {
  if (process.env[key] !== undefined) childEnvironment[key] = process.env[key];
}

const transport = new StdioClientTransport({
  command: process.execPath,
  args: [resolve(reaRoot, "scripts/rea.mjs"), "mcp"],
  cwd: reaRoot,
  env: childEnvironment,
  stderr: "pipe",
});
let stderr = "";
transport.stderr?.on("data", (chunk) => {
  if (stderr.length < 1024 * 1024) {
    stderr += chunk.toString("utf8").slice(0, 1024 * 1024 - stderr.length);
  }
});

const client = new Client({ name: "apkde-rea-batch", version: "1" });
let failures = 0;

const save = async (name, value) => {
  await writeFile(resolve(output, name), JSON.stringify(value, null, 2) + "\n", "utf8");
};

const call = async (name, args, stem, definitions) => {
  try {
    const definition = definitions.get(name);
    if (definition === undefined) throw new Error("REA MCP tool is unavailable: " + name);
    const result = await client.callTool(
      { name, arguments: args },
      { timeout: 630_000, toolDefinition: definition },
    );
    await save(stem + ".json", { tool: name, arguments: args, result });
    const failed = result.isError === true;
    await writeFile(resolve(output, stem + ".exit"), failed ? "1\n" : "0\n", "utf8");
    if (failed) failures += 1;
  } catch (cause) {
    failures += 1;
    await save(stem + ".json", {
      tool: name,
      arguments: args,
      error: cause instanceof Error ? { name: cause.name, message: cause.message, stack: cause.stack } : String(cause),
    });
    await writeFile(resolve(output, stem + ".exit"), "1\n", "utf8");
  }
};

try {
  await client.connect(transport, { timeout: 30_000 });
  const catalog = await client.listTools(undefined, { timeout: 30_000 });
  const definitions = new Map(catalog.tools.map((tool) => [tool.name, tool]));
  await save(
    "rea-tools.json",
    catalog.tools.map(({ name, description, inputSchema, outputSchema }) => ({
      name,
      description,
      inputSchema,
      ...(outputSchema === undefined ? {} : { outputSchema }),
    })),
  );

  // Status first: this records the full REA capability/provider inventory
  // without opening a target or starting an analysis engine.
  await call("binary_session", {}, "rea-session-status", definitions);

  // These three requests share one REA server and one retained JADX provider.
  await call("inspect_android_package", { path: target }, "android-package", definitions);
  await call("search_android_classes", { path: target, query: "" }, "android-classes", definitions);
  await call("inspect_android_jni_bindings", { path: target }, "android-jni", definitions);
  await call("decode_android_resources", { path: target }, "android-resources", definitions);
} catch (cause) {
  failures += 1;
  await save("rea-mcp-startup-error.json", {
    error: cause instanceof Error ? { name: cause.name, message: cause.message, stack: cause.stack } : String(cause),
  });
} finally {
  try {
    await client.close();
  } catch (cause) {
    failures += 1;
    await save("rea-mcp-client-cleanup-error.json", {
      error: cause instanceof Error ? { name: cause.name, message: cause.message } : String(cause),
    });
  }
  try {
    await transport.close();
  } catch (cause) {
    failures += 1;
    await save("rea-mcp-transport-cleanup-error.json", {
      error: cause instanceof Error ? { name: cause.name, message: cause.message } : String(cause),
    });
  }
  await writeFile(resolve(output, "rea-mcp.stderr.log"), stderr, "utf8");
}

await writeFile(resolve(output, "rea-batch.exit"), failures === 0 ? "0\n" : "1\n", "utf8");
process.exitCode = failures === 0 ? 0 : 1;
