// Targeted V4 protocol-gap xref/decompilation export for the full libgtav.so engine image.
// Usage: -postScript ExportV4ProtocolGapXrefs.java <output-directory>
// V4 has no V2 e161/e173 payloads. This script imports only V4 libgtav.so and exports
// the owning functions for transaction, auth, serializer, response and HTTP markers.
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

public class ExportV4ProtocolGapXrefs extends GhidraScript {
    private static final String[] NEEDLES = {
        "GameTransactionBaseHttpTask",
        "GameTransactionHttpTask",
        "BaseSessionGameTransactionHttpTask",
        "HeartbeatGameTransactionHttpTask",
        "HeartBeatGameTransactionHttpTask",
        "GetBalanceGameTransactionHttpTask",
        "SessionRestartGameTransactionHttpTask",
        "SessionStartGameTransactionHttpTask",
        "GetCatalogVersionHttpTask",
        "GetCatalogGameTransactionHttpTask",
        "NULLGameTransactionHttpTask",
        "netGameTransactionHostName",
        "netGameTransactionTitleName",
        "netGameTransactionTitleVersion",
        "netGameTransactionsNoToken",
        "netGameTransactionsServerApp",
        "ApplyServiceTokenHeader",
        "GamePlayServices",
        "GameTransactions.asmx",
        "RSACCESS token=",
        "GSTOKEN token=",
        "RsonWriter",
        "RsonReader",
        "TransactionNonce",
        "transactionNonceSeed",
        "catalogVersion",
        "catalogCrc",
        "CatalogCRC",
        "CurrentCatalogVersion",
        "GetCatalogVersion",
        "GameVersion",
        "ResponseCode",
        "timeIntervalSec",
        "playerbalance",
        "inventoryItems",
        "itemId",
        "application/text",
        "Transfer-Encoding",
        "Content-Length",
        "UpdateData",
        "GetCatalog",
        "SessionStart",
        "SessionRestart",
        "GetBalance",
        "GetTransactionEventErrorCode",
        "auth.asmx/CreateTicketSc3",
        "Conductor.asmx/Route",
        "auth.asmx/CreateScAuthToken",
        "rlTitleId",
        "netHttpRequest",
        "netHttpConnection"
    };

    private BufferedWriter matchesOut;
    private BufferedWriter xrefsOut;
    private BufferedWriter functionsOut;
    private DecompInterface decompiler;
    private final Map<String, Function> owners = new LinkedHashMap<>();
    private final Map<String, Integer> counts = new LinkedHashMap<>();
    private int stringsMatched;
    private int referencesFound;

    private String clean(String value) {
        return value.replace("\t", " ").replace("\r", " ").replace("\n", " ");
    }

    private boolean matches(String value) {
        String lower = value.toLowerCase();
        for (String needle : NEEDLES) {
            if (lower.contains(needle.toLowerCase())) return true;
        }
        return false;
    }

    private void recordString(Address address, String value) throws Exception {
        if (value.length() < 5 || !matches(value)) return;
        String safe = clean(value);
        matchesOut.write(currentProgram.getName() + "\t" + address + "\t" + safe + "\n");
        stringsMatched++;
        for (String needle : NEEDLES) {
            if (safe.toLowerCase().contains(needle.toLowerCase())) {
                counts.put(needle, counts.getOrDefault(needle, 0) + 1);
            }
        }
        ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(address);
        int count = 0;
        while (refs.hasNext() && !monitor.isCancelled()) {
            Reference ref = refs.next();
            Address from = ref.getFromAddress();
            Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
            String ownerAddress = owner == null ? "<no_function>" : owner.getEntryPoint().toString();
            String ownerName = owner == null ? "<no_function>" : owner.getName();
            xrefsOut.write(currentProgram.getName() + "\t" + address + "\t" + safe + "\t" +
                from + "\t" + ownerAddress + "\t" + clean(ownerName) + "\t" +
                ref.getReferenceType().getName() + "\n");
            referencesFound++;
            count++;
            if (owner != null) owners.put(owner.getEntryPoint().toString(), owner);
        }
        println("V4_PROTOCOL_STRING " + address + " xrefs=" + count + " " + safe);
    }

    private void scanBlock(MemoryBlock block) throws Exception {
        long blockSize = block.getSize();
        if (!block.isInitialized() || !block.isRead() || block.isExecute() ||
            blockSize <= 0 || blockSize > Integer.MAX_VALUE) return;
        byte[] bytes = new byte[(int)blockSize];
        block.getBytes(block.getStart(), bytes);
        StringBuilder value = new StringBuilder();
        Address start = block.getStart();
        for (int i = 0; i < bytes.length; i++) {
            int b = bytes[i] & 0xff;
            if (b >= 0x20 && b <= 0x7e) {
                if (value.length() == 0) start = block.getStart().add(i);
                if (value.length() < 4096) value.append((char)b);
            } else {
                if (value.length() >= 5) recordString(start, value.toString());
                value.setLength(0);
            }
        }
        if (value.length() >= 5) recordString(start, value.toString());
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new Exception("Missing output directory");
        File outDir = new File(args[0]);
        if (!outDir.exists() && !outDir.mkdirs()) throw new Exception("Cannot create " + outDir);

        File matchesFile = new File(outDir, "matched-strings.tsv");
        File xrefsFile = new File(outDir, "string-xrefs.tsv");
        File functionsFile = new File(outDir, "referencing-functions.c");
        decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);

        try (BufferedWriter m = new BufferedWriter(new FileWriter(matchesFile, StandardCharsets.UTF_8));
             BufferedWriter x = new BufferedWriter(new FileWriter(xrefsFile, StandardCharsets.UTF_8));
             BufferedWriter f = new BufferedWriter(new FileWriter(functionsFile, StandardCharsets.UTF_8))) {
            matchesOut = m;
            xrefsOut = x;
            functionsOut = f;
            matchesOut.write("program\tstring_address\tstring\n");
            xrefsOut.write("program\tstring_address\tstring\tref_from\tfunction_entry\tfunction_name\tref_type\n");
            functionsOut.write("/* Targeted Ghidra decompilation of V4 libgtav.so protocol-gap markers. */\n");

            MemoryBlock[] blocks = currentProgram.getMemory().getBlocks();
            int scanned = 0;
            for (MemoryBlock block : blocks) {
                if (monitor.isCancelled()) break;
                scanBlock(block);
                scanned++;
                if (scanned % 8 == 0) {
                    matchesOut.flush();
                    xrefsOut.flush();
                }
            }
            println("V4_PROTOCOL_BLOCKS_SCANNED " + scanned +
                " strings_matched=" + stringsMatched +
                " xrefs=" + referencesFound +
                " unique_xref_functions=" + owners.size());

            int decompiled = 0;
            int failed = 0;
            for (Map.Entry<String, Function> entry : owners.entrySet()) {
                if (monitor.isCancelled()) break;
                Function function = entry.getValue();
                DecompileResults result = decompiler.decompileFunction(function, 60, monitor);
                if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
                    functionsOut.write("\n/* " + function.getEntryPoint() + " " + clean(function.getName()) + " */\n");
                    functionsOut.write(result.getDecompiledFunction().getC());
                    functionsOut.write("\n");
                    decompiled++;
                } else {
                    String error = result == null ? "null" : result.getErrorMessage();
                    functionsOut.write("\n/* DECOMPILE_FAILED " + function.getEntryPoint() + " " +
                        clean(function.getName()) + " " + clean(error) + " */\n");
                    failed++;
                }
                if ((decompiled + failed) % 10 == 0) {
                    functionsOut.flush();
                    xrefsOut.flush();
                    matchesOut.flush();
                }
            }
            functionsOut.flush();
            xrefsOut.flush();
            matchesOut.flush();

            try (BufferedWriter summary = new BufferedWriter(
                    new FileWriter(new File(outDir, "summary.txt"), StandardCharsets.UTF_8))) {
                summary.write("program=" + currentProgram.getName() + "\n");
                summary.write("memory_blocks_scanned=" + scanned + "\n");
                summary.write("protocol_strings_matched=" + stringsMatched + "\n");
                summary.write("references_found=" + referencesFound + "\n");
                summary.write("unique_referencing_functions=" + owners.size() + "\n");
                summary.write("functions_decompiled=" + decompiled + "\n");
                summary.write("functions_failed=" + failed + "\n");
                for (Map.Entry<String, Integer> count : counts.entrySet()) {
                    summary.write("string_match_" + count.getKey().replace(' ', '_') +
                        "=" + count.getValue() + "\n");
                }
            }
            println("V4_PROTOCOL_GAP_EXPORT_COMPLETE functions=" + owners.size() +
                " decompiled=" + decompiled + " failed=" + failed);
        } finally {
            decompiler.dispose();
        }
    }
}