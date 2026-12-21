// Export the helpers selected by rlInit and XREF consumers of the helper-result handle.
// Addresses are independently recovered per payload; never infer e173 from an e161 delta.
// Usage: -postScript ExportRosHostResultXrefs.java <output-tsv>
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import ghidra.program.model.symbol.Symbol;
import ghidra.program.model.symbol.SymbolIterator;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashSet;
import java.util.Set;

public class ExportRosHostResultXrefs extends GhidraScript {
    private DecompInterface decompiler;
    private BufferedWriter functionWriter;
    private Set<String> emitted = new LinkedHashSet<>();

    private void decompile(Function function, String label) throws Exception {
        decompile(function, label, functionWriter, emitted);
    }

    private void decompile(Function function, String label, BufferedWriter destination,
                           Set<String> emittedFunctions) throws Exception {
        if (function == null || !emittedFunctions.add(function.getEntryPoint().toString())) return;
        println("RESULT_FLOW_DECOMPILE " + label + " " + function.getEntryPoint() + " " + function.getName());
        DecompileResults result = decompiler.decompileFunction(function, 60, monitor);
        if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
            destination.write("\n/* " + label + " " + function.getEntryPoint() + " " + function.getName() + " */\n");
            destination.write(result.getDecompiledFunction().getC());
            destination.write("\n");
            println("RESULT_FLOW_DECOMPILE_OK " + function.getEntryPoint());
        } else {
            String error = result == null ? "null_result" : result.getErrorMessage();
            destination.write("\n/* RESULT_FLOW_DECOMPILE_FAILED " + function.getEntryPoint() + ": " + error + " */\n");
            println("RESULT_FLOW_DECOMPILE_FAILED " + function.getEntryPoint() + " " + error);
        }
    }
    private void exportInstructionWindow(String centerAddressText, String label,
                                         BufferedWriter destination) throws Exception {
        Address center = toAddr(centerAddressText);
        Address start = center.subtract(0x80);
        Address end = center.add(0x80);
        InstructionIterator instructions = currentProgram.getListing().getInstructions(start, true);
        int exported = 0;
        boolean containsCenter = false;
        while (instructions.hasNext() && !monitor.isCancelled()) {
            Instruction instruction = instructions.next();
            Address address = instruction.getAddress();
            if (address.compareTo(end) > 0) break;
            destination.write(currentProgram.getName() + "\t" + label + "\t" + address + "\t" +
                instruction.toString().replace("\t", " ").replace("\n", " ") + "\n");
            if (address.compareTo(center) >= 0) containsCenter = true;
            exported++;
        }
        println("RL_INIT_INSTRUCTION_WINDOW " + label + " center=" + center +
            " instructions=" + exported + " containsCenter=" + containsCenter);
    }
    private void exportFunctionInstructionRange(String functionEntryText, String fallbackEndText,
                                               String label, BufferedWriter destination) throws Exception {
        Address start = toAddr(functionEntryText);
        Address fallbackEnd = toAddr(fallbackEndText);
        Function function = currentProgram.getFunctionManager().getFunctionAt(start);
        Address end = function == null ? fallbackEnd : function.getBody().getMaxAddress();
        InstructionIterator instructions = currentProgram.getListing().getInstructions(start, true);
        int exported = 0;
        while (instructions.hasNext() && !monitor.isCancelled()) {
            Instruction instruction = instructions.next();
            Address address = instruction.getAddress();
            if (address.compareTo(end) > 0) break;
            destination.write(currentProgram.getName() + "\t" + label + "\t" + address + "\t" +
                instruction.toString().replace("\t", " ").replace("\n", " ") + "\n");
            exported++;
        }
        println("RL_INIT_CALLER_FULL_INSTRUCTION_RANGE " + label + " start=" + start +
            " end=" + end + " instructions=" + exported +
            " function=" + (function == null ? "<missing>" : function.getName()));
    }


    private void exportCStringBytes(String addressText, String label, BufferedWriter destination)
            throws Exception {
        Address address = toAddr(addressText);
        StringBuilder hex = new StringBuilder();
        StringBuilder ascii = new StringBuilder();
        int count = 0;
        while (count < 64 && currentProgram.getMemory().contains(address.add(count))) {
            int value = currentProgram.getMemory().getByte(address.add(count)) & 0xff;
            if (value == 0) break;
            if (count != 0) hex.append(' ');
            hex.append(String.format("%02x", value));
            ascii.append(value >= 0x20 && value <= 0x7e ? (char)value : '.');
            count++;
        }
        destination.write(currentProgram.getName() + "\t" + label + "\t" + address + "\t" +
            hex + "\t" + ascii + "\n");
        println("HTTP_PROTOCOL_CONSTANT " + label + " address=" + address + " bytes=" + count);
    }

    private int exportReferenceOwners(Address target, String targetLabel,
                                      BufferedWriter xrefWriter, BufferedWriter functionOutput,
                                      Set<String> emittedFunctions) throws Exception {
        ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
        int count = 0;
        while (refs.hasNext() && !monitor.isCancelled()) {
            Reference ref = refs.next();
            Address from = ref.getFromAddress();
            Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
            String ownerName = owner == null ? "<no_function>" : owner.getName();
            xrefWriter.write(currentProgram.getName() + "\t" + target + "\t" + targetLabel + "\t" +
                from + "\t" + ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                ref.getReferenceType().getName() + "\n");
            count++;
            if (owner != null && !owner.getName().startsWith("_INIT_") &&
                !owner.getName().startsWith("_GLOBAL__sub_I")) {
                decompile(owner, "HTTP_PENDING_OP_XREF_" + targetLabel, functionOutput, emittedFunctions);
            }
        }
        println("HTTP_PENDING_OP_XREFS " + targetLabel + " " + target + " references=" + count);
        return count;
    }


    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new Exception("Missing output TSV path");
        String programName = currentProgram.getName();
        String[] helperAddresses;
        String resultGlobal;
        String[] accessInfoGlobals;
        String[] httpDispatcherAddresses;
        String[] outerResponseParserAddresses;
        String[] outerResponseFieldHelperAddresses;
        String[] accessInfoLifecycleAddresses;
        if (programName.contains("e161")) {
            helperAddresses = new String[] {"02d21dfc", "02d21f40"};
            resultGlobal = "0479c3b8";
            accessInfoGlobals = new String[] {"047957c0", "04795e00", "047972f8", "047972fc", "04797384", "04797ba4", "04795e48", "04795e50", "04795e58", "04795e60", "047972c8", "047b0330", "047b0338"};
            httpDispatcherAddresses = new String[] {"02d6eda4"};
            outerResponseParserAddresses = new String[] {"02d81088", "02d81b00", "02d815d0"};
            outerResponseFieldHelperAddresses = new String[] {"02d82924", "02d82f48", "02d83504"};
            // The Access Info init path registers LAB_02d511e8 with __cxa_atexit.
            // Also export the init owner so buffer initialization and cleanup registration can be read together.
            // 02d53ed0 is another executable XREF site passing the shared buffer; recover its owner too.
            accessInfoLifecycleAddresses = new String[] {"02d511e8", "02d52b9c", "02d53ed0"};
        } else if (programName.contains("e173")) {
            helperAddresses = new String[] {"02d42c18", "02d42d5c"};
            resultGlobal = "047d17b8";
            accessInfoGlobals = new String[] {"047cabc0", "047cb200", "047cc6f8", "047cc6fc", "047cc784", "047ccfa4", "047cb248", "047cb250", "047cb258", "047cb260", "047cc6c8", "047e5730", "047e5738"};
            httpDispatcherAddresses = new String[] {"02d8fbc0"};
            outerResponseParserAddresses = new String[] {"02da1ea4", "02da291c", "02da23ec"};
            outerResponseFieldHelperAddresses = new String[] {"02da3740", "02da3d64", "02da4320"};
            // This address is the verified _INIT_126 owner for writes to the e173 global
            // Access Info state/buffer passed into the outer CreateTicketSc3 task.
            // These executable XREF sites also pass DAT_047cb200; export them to identify init/cleanup owners.
            accessInfoLifecycleAddresses = new String[] {"02d739b8", "02d74cec", "02d72028"};
        } else {
            throw new Exception("No independently verified ROS helper addresses for " + programName);
        }

        File output = new File(args[0]);
        File parent = output.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new Exception("Cannot create output directory: " + parent);
        }
        File functionOutput = new File(parent, "ros-host-result-functions.c");
        File transactionTaskOwnerFunctionOutput = new File(parent, "ros-transaction-task-owner-functions.c");
        File accessInfoXrefOutput = new File(parent, "ros-access-info-xrefs.tsv");
        File accessInfoFunctionOutput = new File(parent, "ros-access-info-functions.c");
        decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);

        try (BufferedWriter writer = new BufferedWriter(new FileWriter(output, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(functionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            writer.write("program\ttarget_address\tfrom_address\tfrom_function\treference_type\n");
            functionWriter.write("/* rlInit helper bodies and helper-result global XREF consumers; Ghidra pseudocode, not original source. */\n");

            // Export the static initialization/atexit path that owns the global response buffer object.
            // For each independently recovered address, use its containing function when Ghidra has one;
            // otherwise create a function only if the address lies in executable memory.
            for (String value : accessInfoLifecycleAddresses) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) {
                        try { function = createFunction(address, null); }
                        catch (Exception ex) { println("ACCESS_INFO_LIFECYCLE_FORCE_FAILED " + value + " " + ex.getMessage()); }
                    }
                }
                if (function == null) println("ACCESS_INFO_LIFECYCLE_MISSING " + value);
                else decompile(function, "ACCESS_INFO_BUFFER_LIFECYCLE");
            }


            // Trace callers of the service-scoped Authorization and host-selection helpers.
            // These callsites reveal which transaction task classes supply the service index and
            // help distinguish service IDs from the unrelated HTTP method selector at +0x4fc.
            String[] serviceIndexMethodAddresses = programName.contains("e161")
                ? new String[] {"027b3928", "027b2dd8"}
                : new String[] {"027d1a40", "027d0ef0"};
            File serviceIndexCallersOutput = new File(parent, "ros-service-index-callers.tsv");
            File serviceIndexCallersFunctions = new File(parent, "ros-service-index-callers.c");
            emitted = new LinkedHashSet<>();
            try (BufferedWriter callerWriter = new BufferedWriter(new FileWriter(serviceIndexCallersOutput, StandardCharsets.UTF_8));
                 BufferedWriter callerFunctions = new BufferedWriter(new FileWriter(serviceIndexCallersFunctions, StandardCharsets.UTF_8))) {
                callerWriter.write("program\ttarget_method\tfrom_address\tfrom_function\treference_type\n");
                callerFunctions.write("/* Callers of service-scoped Authorization/host helpers; Ghidra pseudocode, not original source. */\n");
                functionWriter = callerFunctions;
                for (String value : serviceIndexMethodAddresses) {
                    Address target = toAddr(value);
                    ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                    int count = 0;
                    while (refs.hasNext() && !monitor.isCancelled()) {
                        Reference ref = refs.next();
                        Address from = ref.getFromAddress();
                        Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                        String ownerName = owner == null ? "<no_function>" : owner.getName();
                        callerWriter.write(programName + "\t" + value + "\t" + from + "\t" +
                            ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                            ref.getReferenceType().getName() + "\n");
                        count++;
                        if (owner != null && !owner.getName().startsWith("_INIT_") &&
                            !owner.getName().startsWith("_GLOBAL__sub_I")) {
                            decompile(owner, "SERVICE_INDEX_HELPER_CALLER");
                        }
                    }
                    println("SERVICE_INDEX_HELPER_XREFS " + value + " references=" + count);
                }
            }
            // The caller pseudocode writer is closed at the end of the try-with-resources
            // block above. Restore the main function writer before exporting any more helpers.
            functionWriter = funcs;
            emitted = new LinkedHashSet<>();

            // The service-helper XREFs are data references into transaction vtables, not direct
            // code callsites. Export a bounded qword window around each DATA reference. Extend the
            // positive range through +0x180 so virtual slots +0xa8 (Configure's unresolved vcall)
            // and +0x110 (ApplyServiceTokenHeader's unresolved predicate vcall) are both captured.
            File serviceIndexVtableContextOutput = new File(parent, "ros-service-index-vtable-context.tsv");
            try (BufferedWriter contextWriter = new BufferedWriter(
                    new FileWriter(serviceIndexVtableContextOutput, StandardCharsets.UTF_8))) {
                contextWriter.write("program\tmethod_target\treference_address\treference_type\trelative_offset\tcell_address\tcell_symbol\traw_value\tpointer_symbol\tpointer_function\n");
                Set<String> emittedContext = new LinkedHashSet<>();
                for (String value : serviceIndexMethodAddresses) {
                    Address target = toAddr(value);
                    ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                    while (refs.hasNext() && !monitor.isCancelled()) {
                        Reference ref = refs.next();
                        if (!ref.getReferenceType().isData()) continue;
                        Address from = ref.getFromAddress();
                        for (long delta = -0x80; delta <= 0x180; delta += 8) {
                            Address cell = from.add(delta);
                            if (!currentProgram.getMemory().contains(cell) ||
                                !currentProgram.getMemory().contains(cell.add(7))) continue;
                            String key = value + "|" + from + "|" + delta;
                            if (!emittedContext.add(key)) continue;
                            long pointer;
                            try {
                                pointer = currentProgram.getMemory().getLong(cell);
                            } catch (Exception ex) {
                                contextWriter.write(programName + "\t" + value + "\t" + from + "\t" +
                                    ref.getReferenceType().getName() + "\t" + delta + "\t" + cell +
                                    "\t\t<unreadable:" + ex.getClass().getSimpleName() + ">\t\t\n");
                                continue;
                            }
                            Symbol cellSymbol = currentProgram.getSymbolTable().getPrimarySymbol(cell);
                            String cellSymbolName = cellSymbol == null ? "" : cellSymbol.getName(true);
                            String rawValue = "0x" + Long.toUnsignedString(pointer, 16);
                            String pointerSymbolName = "";
                            String pointerFunctionName = "";
                            if (pointer != 0L) {
                                try {
                                    Address pointerAddress = toAddr(Long.toUnsignedString(pointer, 16));
                                    if (currentProgram.getMemory().contains(pointerAddress)) {
                                        Symbol pointerSymbol = currentProgram.getSymbolTable().getPrimarySymbol(pointerAddress);
                                        if (pointerSymbol != null) pointerSymbolName = pointerSymbol.getName(true);
                                        Function pointerFunction = currentProgram.getFunctionManager().getFunctionAt(pointerAddress);
                                        if (pointerFunction == null) {
                                            pointerFunction = currentProgram.getFunctionManager().getFunctionContaining(pointerAddress);
                                        }
                                        if (pointerFunction != null) pointerFunctionName = pointerFunction.getName();
                                    } else {
                                        pointerSymbolName = "<outside-program-memory>";
                                    }
                                } catch (Exception ex) {
                                    pointerSymbolName = "<unresolved:" + ex.getClass().getSimpleName() + ">";
                                }
                            } else {
                                pointerSymbolName = "<null>";
                            }
                            contextWriter.write(programName + "\t" + value + "\t" + from + "\t" +
                                ref.getReferenceType().getName() + "\t" + delta + "\t" + cell + "\t" +
                                cellSymbolName.replace("\t", " ") + "\t" + rawValue + "\t" +
                                pointerSymbolName.replace("\t", " ") + "\t" +
                                pointerFunctionName.replace("\t", " ") + "\n");
                        }
                    }
                }
            }
            println("SERVICE_INDEX_VTABLE_CONTEXT_EXPORTED " + serviceIndexVtableContextOutput.getAbsolutePath());

            // For the four C++ transaction vtables, the symbol marks the ABI header:
            // offset-to-top followed by the RTTI pointer. The object-facing vptr is the
            // first virtual-function slot at symbol +0x10. The Access Info task tables
            // are custom tables whose start is already their address point.
            String[][] taskVtableTargets = programName.contains("e161")
                ? new String[][] {
                    {"HeartBeatGameTransactionHttpTask", "03276fe0", "03276ff0"},
                    {"GetCatalogGameTransactionHttpTask", "03277338", "03277348"},
                    {"SessionRestartGameTransactionHttpTask", "03277498", "032774a8"},
                    {"GetBalanceGameTransactionHttpTask", "032775f8", "03277608"},
                    {"manager_access_info_task", "0329cfc8", "0329cfc8"},
                    {"per_service_refresh_task", "0329fe30", "0329fe30"}
                }
                : new String[][] {
                    {"HeartBeatGameTransactionHttpTask", "03299138", "03299148"},
                    {"GetCatalogGameTransactionHttpTask", "03299490", "032994a0"},
                    {"SessionRestartGameTransactionHttpTask", "032995f0", "03299600"},
                    {"GetBalanceGameTransactionHttpTask", "03299750", "03299760"},
                    {"manager_access_info_task", "032bf120", "032bf120"},
                    {"per_service_refresh_task", "032c1f88", "032c1f88"}
                };
            File taskVtableXrefsOutput = new File(parent, "ros-service-task-vtable-xrefs.tsv");
            try (BufferedWriter taskVtableWriter = new BufferedWriter(
                    new FileWriter(taskVtableXrefsOutput, StandardCharsets.UTF_8));
                 BufferedWriter transactionTaskOwnerWriter = new BufferedWriter(
                    new FileWriter(transactionTaskOwnerFunctionOutput, StandardCharsets.UTF_8))) {
                taskVtableWriter.write("program\ttask_name\tvtable_start\tvtable_address_point\tvtable_symbol\treference_address\treference_type\towner_function\towner_entry\n");
                transactionTaskOwnerWriter.write("/* Transaction task vtable XREF owners; Ghidra pseudocode, not original source. */\n");
                Set<String> emittedOwners = new LinkedHashSet<>();
                Set<String> emittedTransactionTaskOwners = new LinkedHashSet<>();
                for (String[] descriptor : taskVtableTargets) {
                    String taskName = descriptor[0];
                    String tableStart = descriptor[1];
                    String addressPoint = descriptor[2];
                    Address target = toAddr(addressPoint);
                    Symbol targetSymbol = currentProgram.getSymbolTable().getPrimarySymbol(target);
                    String targetName = targetSymbol == null ? "" : targetSymbol.getName(true);
                    ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                    int count = 0;
                    while (refs.hasNext() && !monitor.isCancelled()) {
                        Reference ref = refs.next();
                        Address from = ref.getFromAddress();
                        Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                        String ownerName = owner == null ? "<no_function>" : owner.getName();
                        String ownerEntry = owner == null ? "" : owner.getEntryPoint().toString();
                        taskVtableWriter.write(programName + "\t" + taskName + "\t" +
                            tableStart + "\t" + addressPoint + "\t" +
                            targetName.replace("\t", " ") + "\t" + from + "\t" +
                            ref.getReferenceType().getName() + "\t" +
                            ownerName.replace("\t", " ") + "\t" + ownerEntry + "\n");
                        count++;
                        if (owner != null && !owner.isThunk() &&
                            !owner.getName().startsWith("_INIT_") &&
                            !owner.getName().startsWith("_GLOBAL__sub_I_")) {
                            String ownerKey = owner.getEntryPoint().toString();
                            if (emittedOwners.add(ownerKey)) {
                                if (taskName.endsWith("GameTransactionHttpTask")) {
                                    decompile(owner, "TRANSACTION_TASK_VTABLE_OWNER",
                                        transactionTaskOwnerWriter, emittedTransactionTaskOwners);
                                    // The HeartBeat owner uses the generic rlTaskBase::Configure
                                    // template rather than the base transaction Configure overload.
                                    // Export direct Configure callees so that this distinct path can
                                    // be checked for the service-index write at task +0x7c0.
                                    for (Function callee : owner.getCalledFunctions(monitor)) {
                                        if (callee != null && !callee.isThunk() &&
                                            callee.getName().contains("Configure")) {
                                            println("TRANSACTION_TASK_CONFIGURE_CALLEE " +
                                                owner.getEntryPoint() + " -> " +
                                                callee.getEntryPoint() + " " + callee.getName());
                                            decompile(callee, "TRANSACTION_TASK_CONFIGURE_CALLEE",
                                                transactionTaskOwnerWriter, emittedTransactionTaskOwners);
                                        }
                                    }
                                } else {
                                    decompile(owner, "SERVICE_TASK_VTABLE_OWNER");
                                    // The per-service request uses the shared form-field builder.
                                    // Export its rlHttpTask base constructor and request reset/setup
                                    // helpers to locate the initializer for builder mode bit3.
                                    if (taskName.equals("per_service_refresh_task")) {
                                        for (Function callee : owner.getCalledFunctions(monitor)) {
                                            if (callee == null || callee.isThunk()) continue;
                                            String calleeName = callee.getName();
                                            if (calleeName.contains("rlHttpTask") ||
                                                calleeName.equals("FUN_02d795c4") ||
                                                calleeName.equals("FUN_02d9a3e0")) {
                                                println("SERVICE_TASK_DIRECT_CALLEE " +
                                                    owner.getEntryPoint() + " -> " +
                                                    callee.getEntryPoint() + " " + calleeName);
                                                decompile(callee, "SERVICE_TASK_DIRECT_CALLEE");
                                                if (calleeName.contains("rlHttpTask")) {
                                                    // rlHttpTask initializes its embedded request-field
                                                    // builder at task +0xa0. Export that constructor too:
                                                    // it owns the initial mode byte (task +0x740, bit3).
                                                    for (Function nested : callee.getCalledFunctions(monitor)) {
                                                        if (nested != null && !nested.isThunk() &&
                                                            (nested.getName().equals("FUN_02cfb51c") ||
                                                             nested.getName().equals("FUN_02d1c338"))) {
                                                            println("SERVICE_TASK_BUILDER_CONSTRUCTOR " +
                                                                callee.getEntryPoint() + " -> " +
                                                                nested.getEntryPoint() + " " + nested.getName());
                                                            decompile(nested, "SERVICE_TASK_BUILDER_CONSTRUCTOR");
                                                        }
                                                    }
                                                }
                                                if (calleeName.equals("FUN_02d795c4") ||
                                                    calleeName.equals("FUN_02d9a3e0")) {
                                                    for (Function nested : callee.getCalledFunctions(monitor)) {
                                                        if (nested != null && !nested.isThunk() &&
                                                            (nested.getName().equals("FUN_02cfb8e8") ||
                                                             nested.getName().equals("FUN_02d1c704"))) {
                                                            println("SERVICE_TASK_RESET_HELPER " +
                                                                callee.getEntryPoint() + " -> " +
                                                                nested.getEntryPoint() + " " + nested.getName());
                                                            decompile(nested, "SERVICE_TASK_RESET_HELPER");
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    println("SERVICE_TASK_VTABLE_XREFS " + taskName +
                        " address_point=" + addressPoint + " references=" + count);
                }
            }
            println("SERVICE_TASK_VTABLE_XREFS_EXPORTED " + taskVtableXrefsOutput.getAbsolutePath());
            println("TRANSACTION_TASK_OWNER_FUNCTIONS_EXPORTED " +
                transactionTaskOwnerFunctionOutput.getAbsolutePath());

            for (String value : helperAddresses) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    println("HOST_INIT_HELPER_MISSING " + value);
                } else {
                    decompile(function, "HOST_INIT_HELPER");
                }
            }

            // The launch-credential callback queues its nested rlHttpTask through this
            // engine-specific dispatcher. Export the dispatcher body to trace response
            // completion and callback delivery; addresses are independently recovered.
            for (String value : httpDispatcherAddresses) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    println("HTTP_DISPATCHER_MISSING " + value);
                } else {
                    decompile(function, "HTTP_TASK_DISPATCHER");
                }
            }

            // The outer CreateTicketSc3 success handler parses its response into a temporary
            // state object, then passes that state and task +0xe80 to a consumer. Export the
            // three engine-specific helpers so the response schema and consumer can be resolved.
            for (String value : outerResponseParserAddresses) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) function = createFunction(address, null);
                }
                if (function == null) {
                    println("OUTER_RESPONSE_HELPER_MISSING " + value);
                } else {
                    decompile(function, "OUTER_CREATE_TICKET_RESPONSE_HELPER");
                }
            }

            // The response parser delegates nested/typed field mapping to these independently
            // recovered engine-specific helpers. Export their bodies before assigning semantics.
            for (String value : outerResponseFieldHelperAddresses) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) function = createFunction(address, null);
                }
                if (function == null) {
                    println("OUTER_RESPONSE_FIELD_HELPER_MISSING " + value);
                } else {
                    decompile(function, "OUTER_CREATE_TICKET_FIELD_HELPER");
                }
            }

            // Export transaction URL/access-info methods by their recovered symbol names.
            // These methods distinguish service-scoped Access Info from the -rosHost URL path.
            String[] transactionNameHints = new String[] {
                "GetAccessInfoForService", "GetUrlHostName", "rlRosServiceAccessTokenStore",
                "GetServicePath", "GetServiceName", "UsesGSToken", "UseHttps",
                // CreateTicketSc3 response-to-ticket-buffer follow-up helpers (version-specific).
                "FUN_02da0fc4", "FUN_02d801a8",
                // Launch-credential HTTP task configuration/request-path helpers.
                // Independently recovered per engine; export to inspect request/response plumbing.
                "FUN_02d795c4", "FUN_02da8324",
                // Per-service Access Info request configuration helpers and method selector mapper.
                "FUN_02d9a3e0", "FUN_02cfbdb0",
                // Per-engine form-field append helpers and transport dispatch routines.
                "FUN_02cfcd00", "FUN_02d1db1c", "FUN_02d012f8", "FUN_02d1cbcc",
                // Discover named task framework completion candidates, not just enqueue.
                "rlTaskBase::Update", "rlTaskBase::Complete", "rlTaskBase::Process",
                "rlHttpTask::Update", "rlHttpTask::Complete", "rlHttpTask::Process",
                "rlHttpTask::On", "rlTaskManager::Update", "rlTaskManager::Process",
                // Access Info observer-list callback bodies registered under the +0x640 state subobject.
                "FUN_02d8d89c", "FUN_02dbc374", "FUN_02dde108",
                // Assigned-server subtree helpers called by per-service response handlers.
                "FUN_02d58f58", "FUN_02d79d74"
            };
            FunctionIterator allFunctions = currentProgram.getFunctionManager().getFunctions(true);
            while (allFunctions.hasNext() && !monitor.isCancelled()) {
                Function function = allFunctions.next();
                String functionName = function.getName();
                for (String hint : transactionNameHints) {
                    if (functionName.contains(hint)) {
                        decompile(function, "ROS_TRANSACTION_METHOD");
                        break;
                    }
                }
            }




            // Some compiler-generated request helpers are referenced by address but are not
            // reliably named/decompiled by the general symbol-hint scan. Recover only these
            // independently observed executable addresses for the two payloads.
            String[] requestBuilderHelperAddresses = programName.contains("e161")
                ? new String[] {"02d012f8", "02cfcd00", "02cfcdec", "02cfd0b0", "02cfd310"}
                : new String[] {"02d22114", "02d1cbcc", "02d1db1c", "02d1dc08", "02d1decc"};
            for (String value : requestBuilderHelperAddresses) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) {
                        try {
                            function = createFunction(address, null);
                            println("REQUEST_BUILDER_FORCE_FUNCTION " + value + " " +
                                (function == null ? "not_created" : function.getName()));
                        } catch (Exception ex) {
                            println("REQUEST_BUILDER_FORCE_FUNCTION_FAILED " + value + " " + ex.getMessage());
                        }
                    }
                }
                if (function != null) decompile(function, "REQUEST_BUILDER_HELPER");
                else println("REQUEST_BUILDER_HELPER_MISSING " + value);
            }

            // The request wrapper stores its method selector at netHttpRequest +0x4fc.
            // The response/signature path indexes one of these engine-specific pointer tables
            // with that same selector. Export the raw pointer and pointed-to C string for each
            // entry so selector-to-verb mapping is evidence-based, not inferred from enum values.
            String methodTableAddress = programName.contains("e161") ? "0338bfd8" : "033ae918";
            File methodTableOutput = new File(parent, "ros-http-method-table.tsv");
            try (BufferedWriter methodWriter = new BufferedWriter(new FileWriter(methodTableOutput, StandardCharsets.UTF_8))) {
                methodWriter.write("program\ttable_address\tselector\tstring_pointer\tvalue\n");
                Address tableAddress = toAddr(methodTableAddress);
                for (int selector = 0; selector < 8; selector++) {
                    Address entryAddress = tableAddress.add(selector * 8L);
                    long pointer = currentProgram.getMemory().getLong(entryAddress);
                    String pointerText = "0x" + Long.toUnsignedString(pointer, 16);
                    String value = "<unreadable>";
                    if (pointer != 0L) {
                        try {
                            Address stringAddress = toAddr(Long.toUnsignedString(pointer, 16));
                            StringBuilder valueBuilder = new StringBuilder();
                            for (int character = 0; character < 128; character++) {
                                byte next = currentProgram.getMemory().getByte(stringAddress.add(character));
                                if (next == 0) break;
                                int unsigned = next & 0xff;
                                if (unsigned < 0x20 || unsigned > 0x7e) {
                                    valueBuilder.append(String.format("\\\\x%02x", unsigned));
                                } else {
                                    valueBuilder.append((char)unsigned);
                                }
                            }
                            value = valueBuilder.toString();
                        } catch (Exception ex) {
                            value = "<unreadable:" + ex.getClass().getSimpleName() + ">";
                        }
                    } else {
                        value = "<null>";
                    }
                    methodWriter.write(programName + "\t" + methodTableAddress + "\t" + selector + "\t" +
                        pointerText + "\t" + value.replace("\t", " ").replace("\n", " ") + "\n");
                }
            }
            println("HTTP_METHOD_TABLE_EXPORTED " + programName + " " + methodTableAddress + " entries=8");
            Address target = toAddr(resultGlobal);
            ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
            int count = 0;
            while (refs.hasNext() && !monitor.isCancelled()) {
                Reference ref = refs.next();
                Address from = ref.getFromAddress();
                Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                String ownerName = owner == null ? "<no_function>" : owner.getName();
                writer.write(programName + "\t" + target + "\t" + from + "\t" +
                    ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                    ref.getReferenceType().getName() + "\n");
                count++;
                if (owner != null && !owner.getName().startsWith("_INIT_") &&
                    !owner.getName().startsWith("_GLOBAL__sub_I")) {
                    decompile(owner, "HELPER_RESULT_CONSUMER");
                }
            }
            println("HELPER_RESULT_GLOBAL " + resultGlobal + " references=" + count);
            if (count == 0) throw new Exception("No references found for verified helper-result global " + resultGlobal);
        }

        // Export read/write references to the version-specific Access Info lookup fields.
        // These are independently observed in GameTransactionBaseHttpTask::GetUrlHostName.
        emitted = new LinkedHashSet<>();
        try (BufferedWriter writer = new BufferedWriter(new FileWriter(accessInfoXrefOutput, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(accessInfoFunctionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            writer.write("program\ttarget_address\tfrom_address\tfrom_function\treference_type\n");
            functionWriter.write("/* XREF owners of service-scoped Access Info and observer-list fields; Ghidra pseudocode, not original source. */\n");
            for (String value : accessInfoGlobals) {
                Address target = toAddr(value);
                ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                int count = 0;
                println("ACCESS_INFO_GLOBAL " + value);
                while (refs.hasNext() && !monitor.isCancelled()) {
                    Reference ref = refs.next();
                    Address from = ref.getFromAddress();
                    Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                    String ownerName = owner == null ? "<no_function>" : owner.getName();
                    writer.write(programName + "\t" + target + "\t" + from + "\t" +
                        ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                        ref.getReferenceType().getName() + "\n");
                    count++;
                    if (owner != null && !owner.getName().startsWith("_INIT_") &&
                        !owner.getName().startsWith("_GLOBAL__sub_I")) {
                        decompile(owner, "ACCESS_INFO_XREF_OWNER");
                    }
                }
                println("ACCESS_INFO_GLOBAL " + value + " references=" + count);
            }
        }
        // Resolve manager, refresh, credential, and nested CreateTicketSc3 HTTP task vtables.
        // The final two vtables are observed in the credential callback constructors:
        // primary task object at offset 0 and HTTP-task subobject at +0x7c0.
        // Addresses are independently recovered per payload; never infer one engine from another.
        // launch_credential_task slot 24 constructs this generic outer HTTP task
        // (primary vptr at object base, HTTP-base subobject at +0x7c0) for CreateTicketSc3.
        // The nested CreateScAuthToken request has a distinct primary task vtable.
        String[] vtableRoles = new String[] {
            "manager_access_info_task", "per_service_refresh_task", "launch_credential_task",
            "launch_credential_http_request_task", "create_ticket_http_task",
            "create_ticket_http_task_http_base"
        };
        String[] vtableAddresses;
        if (programName.contains("e161")) {
            vtableAddresses = new String[] {
                "0329cfc8", "0329fe30", "0329cdf8", "0329cd10", "0329d2d8", "0329d0b0"
            };
        } else {
            vtableAddresses = new String[] {
                "032bf120", "032c1f88", "032bef50", "032bee68", "032bf430", "032bf208"
            };
        }
        File vtableXrefOutput = new File(parent, "ros-access-info-vtable-xrefs.tsv");
        File vtableFunctionOutput = new File(parent, "ros-access-info-vtable-functions.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter writer = new BufferedWriter(new FileWriter(vtableXrefOutput, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(vtableFunctionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            writer.write("program\tvtable_role\tvtable_address\tslot_index\tslot_address\tpointer_value\tfunction_name\tfunction_entry\n");
            functionWriter.write("/* V2 service Access Info task vtables; Ghidra pseudocode, not original source. */\n");
            for (int table = 0; table < vtableAddresses.length; table++) {
                String vtableAddress = vtableAddresses[table];
                String vtableRole = vtableRoles[table];
                Address vtable = toAddr(vtableAddress);
                for (int slot = 0; slot < 40 && !monitor.isCancelled(); slot++) {
                    Address slotAddress = vtable.add(slot * 8L);
                    if (!currentProgram.getMemory().contains(slotAddress) ||
                        !currentProgram.getMemory().contains(slotAddress.add(7))) break;
                    long pointer = currentProgram.getMemory().getLong(slotAddress);
                    if (pointer == 0L) {
                        writer.write(programName + "\t" + vtableRole + "\t" + vtableAddress + "\t" + slot + "\t" + slotAddress + "\t0\t<null>\t\n");
                        continue;
                    }
                    String pointerHex = Long.toUnsignedString(pointer, 16);
                    Address target;
                    try {
                        target = toAddr(pointerHex);
                    } catch (Exception ex) {
                        writer.write(programName + "\t" + vtableRole + "\t" + vtableAddress + "\t" + slot + "\t" + slotAddress + "\t0x" + pointerHex + "\t<invalid-address>\t\n");
                        continue;
                    }
                    if (!currentProgram.getMemory().contains(target)) {
                        writer.write(programName + "\t" + vtableRole + "\t" + vtableAddress + "\t" + slot + "\t" + slotAddress + "\t0x" + pointerHex + "\t<outside-program-memory>\t\n");
                        continue;
                    }
                    Function function = currentProgram.getFunctionManager().getFunctionAt(target);
                    if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(target);
                    // Recover only targeted executable entries that Ghidra did not define
                    // as functions; never turn data/RTTI pointers into functions. Manager slot 18
                    // supplies the final Services.ep candidate component; per-service slot 13 is
                    // its host resolver and slot 18 supplies that task role's final component.
                    boolean managerServiceIdentity = "manager_access_info_task".equals(vtableRole) && slot == 18;
                    boolean perServiceRoute = "per_service_refresh_task".equals(vtableRole) &&
                        (slot == 13 || slot == 18);
                    if (function == null && (managerServiceIdentity || perServiceRoute ||
                        "launch_credential_task".equals(vtableRole) ||
                        "launch_credential_http_request_task".equals(vtableRole) ||
                        "create_ticket_http_task".equals(vtableRole) ||
                        "create_ticket_http_task_http_base".equals(vtableRole))) {
                        ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(target);
                        if (block != null && block.isExecute()) {
                            try {
                                function = createFunction(target, null);
                                println("TASK_VTABLE_FORCE_FUNCTION " + target + " " +
                                    (function == null ? "not_created" : function.getName()));
                            } catch (Exception ex) {
                                println("TASK_VTABLE_FORCE_FUNCTION_FAILED " + target + " " + ex.getMessage());
                            }
                        }
                    }
                    String functionName = function == null ? "<no_function>" : function.getName();
                    String functionEntry = function == null ? "" : function.getEntryPoint().toString();
                    writer.write(programName + "\t" + vtableRole + "\t" + vtableAddress + "\t" + slot + "\t" + slotAddress + "\t0x" + pointerHex + "\t" +
                        functionName.replace("\t", " ").replace("\n", " ") + "\t" + functionEntry + "\n");
                    if (function != null) decompile(function, "ACCESS_INFO_TASK_VTABLE_" + vtableRole + "_SLOT_" + slot);
                }
                println("ACCESS_INFO_TASK_VTABLE " + vtableRole + " " + vtableAddress + " slots_scanned=40");
            }
        }
        // Export GameTransactions endpoint accessors and task-specific response methods by
        // independently recovered e161/e173 addresses. The vtable context showed these slots,
        // but their function bodies were not part of the earlier Run #45 export. Also export the
        // native serializer implementations so internal RsonWriter objects can be mapped without
        // assuming the wire body is JSON.
        String[][] transactionFunctionTargets = programName.contains("e161")
            ? new String[][] {
                {"Base_GetServicePath", "027b2ee8"},
                {"Base_GetServerAppName", "027b2dc0"},
                {"Base_ContentType", "027b2dcc"},
                {"Base_GetServiceName", "027b2db4"},
                {"Base_GetHttpVerb", "0081dae0"},
                {"Base_Serialize", "027b30b0"},
                {"Base_ProcessResponse", "027b31f8"},
                {"HeartBeat_GetServiceEndpoint", "027b68ec"},
                {"HeartBeat_ProcessSuccess", "027aefe4"},
                {"GetCatalog_GetServiceEndpoint", "027b6ddc"},
                {"GetCatalog_ProcessResponse", "027adba0"},
                {"SessionStart_GetServiceEndpoint", "027b6e84"},
                {"SessionRestart_GetServiceEndpoint", "027b6f2c"},
                {"SessionRestart_ProcessSuccess", "027af7f8"},
                {"GetBalance_GetServiceEndpoint", "027b6fd4"},
                {"GetBalance_ProcessSuccess", "027afac0"}
            }
            : new String[][] {
                {"Base_GetServicePath", "027d1000"},
                {"Base_GetServerAppName", "027d0ed8"},
                {"Base_ContentType", "027d0ee4"},
                {"Base_GetServiceName", "027d0ecc"},
                {"Base_GetHttpVerb", "00823d00"},
                {"Base_Serialize", "027d11c8"},
                {"Base_ProcessResponse", "027d1310"},
                {"HeartBeat_GetServiceEndpoint", "027d4a04"},
                {"HeartBeat_ProcessSuccess", "027cd0fc"},
                {"GetCatalog_GetServiceEndpoint", "027d4ef4"},
                {"GetCatalog_ProcessResponse", "027cbcb8"},
                {"SessionStart_GetServiceEndpoint", "027d4f9c"},
                {"SessionRestart_GetServiceEndpoint", "027d5044"},
                {"SessionRestart_ProcessSuccess", "027cd910"},
                {"GetBalance_GetServiceEndpoint", "027d50ec"},
                {"GetBalance_ProcessSuccess", "027cdbd8"}
            };
        File transactionSpecificFunctionOutput = new File(parent, "ros-transaction-specific-functions.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter funcs = new BufferedWriter(
                new FileWriter(transactionSpecificFunctionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            funcs.write("/* GameTransactions endpoint, response and serializer functions; Ghidra pseudocode, not original source. */\\n");
            for (String[] targetInfo : transactionFunctionTargets) {
                Address address = toAddr(targetInfo[1]);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) {
                        try {
                            function = createFunction(address, null);
                            println("TRANSACTION_TARGET_FORCE_FUNCTION " + targetInfo[0] + " " +
                                (function == null ? "not_created" : function.getName()));
                        } catch (Exception ex) {
                            println("TRANSACTION_TARGET_FORCE_FUNCTION_FAILED " + targetInfo[0] + " " + ex.getMessage());
                        }
                    }
                }
                if (function == null) {
                    funcs.write("\\n/* TRANSACTION_TARGET_MISSING " + targetInfo[0] + " " + targetInfo[1] + " */\\n");
                    println("TRANSACTION_TARGET_MISSING " + targetInfo[0] + " " + targetInfo[1]);
                } else {
                    decompile(function, "TRANSACTION_TARGET_" + targetInfo[0], funcs, emitted);
                }
            }
            String[] serializerNameHints = new String[] {
                "GameTransactionItems::Serialize",
                "SessionStartTransaction::Serialize"
            };
            FunctionIterator transactionFunctions = currentProgram.getFunctionManager().getFunctions(true);
            while (transactionFunctions.hasNext() && !monitor.isCancelled()) {
                Function function = transactionFunctions.next();
                for (String hint : serializerNameHints) {
                    if (function.getName().contains(hint)) {
                        decompile(function, "TRANSACTION_SERIALIZER", funcs, emitted);
                        break;
                    }
                }
            }
            // Function names can be shortened even when a qualified C++ name exists in
            // the symbol namespace. Search symbols as a second path and log the exact
            // address used for any transaction serializer candidate.
            SymbolIterator transactionSymbols = currentProgram.getSymbolTable().getAllSymbols(true);
            while (transactionSymbols.hasNext() && !monitor.isCancelled()) {
                Symbol symbol = transactionSymbols.next();
                String fullName = symbol.getName(true);
                boolean serializerSymbol =
                    (fullName.contains("GameTransactionItems") || fullName.contains("SessionStartTransaction")) &&
                    fullName.contains("Serialize");
                if (!serializerSymbol) continue;
                println("TRANSACTION_SERIALIZER_SYMBOL " + fullName + " address=" + symbol.getAddress());
                Function function = currentProgram.getFunctionManager().getFunctionAt(symbol.getAddress());
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(symbol.getAddress());
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(symbol.getAddress());
                    if (block != null && block.isExecute()) {
                        try {
                            function = createFunction(symbol.getAddress(), null);
                        } catch (Exception ex) {
                            println("TRANSACTION_SERIALIZER_FORCE_FUNCTION_FAILED " + fullName + " " + ex.getMessage());
                        }
                    }
                }
                if (function != null) decompile(function, "TRANSACTION_SERIALIZER_SYMBOL", funcs, emitted);
            }

            // Export the static string values passed to SessionStartTransaction's
            // "inventory" and "playerbalance" serializer entries.
            String[][] transactionLiteralTargets = programName.contains("e161")
                ? new String[][] {{"SessionStartFlagValue", "00167c06"}}
                : new String[][] {{"SessionStartFlagValue", "00167e39"}};
            for (String[] literalTarget : transactionLiteralTargets) {
                Address literalAddress = toAddr(literalTarget[1]);
                StringBuilder literalValue = new StringBuilder();
                for (int i = 0; i < 128; i++) {
                    byte value = currentProgram.getMemory().getByte(literalAddress.add(i));
                    if (value == 0) break;
                    if (value >= 0x20 && value <= 0x7e) literalValue.append((char)value);
                    else literalValue.append(String.format("\\\\x%02x", value & 0xff));
                }
                println("TRANSACTION_SERIALIZER_LITERAL " + literalTarget[0] +
                    " address=" + literalAddress + " value=" + literalValue);
                funcs.write("\\\\n/* TRANSACTION_SERIALIZER_LITERAL " + literalTarget[0] +
                    " address=" + literalAddress + " value=" + literalValue + " */\\\\n");
            }

            // Each concrete transaction owner writes its primary task vptr at object offset 0.
            // The same primary address point has ApplyServiceTokenHeader at +0xe8; that method's
            // virtual predicate call reads this vptr at vtable byte offset +0x110. These are the verified +0x110
            // cells for the four concrete manager tasks, not the earlier GetUrlHostName-relative
            // candidates. ApplyServiceTokenHeader uses the predicate's low bit: 1 => GSTOKEN,
            // 0 => RSACCESS. Export the exact targets so their constant return values stay auditable.
            String[][] tokenPredicateSlots = programName.contains("e161")
                ? new String[][] {
                    {"HeartBeat_UsesGSToken", "03277100"},
                    {"GetCatalog_UsesGSToken", "03277458"},
                    {"SessionRestart_UsesGSToken", "032775b8"},
                    {"GetBalance_UsesGSToken", "03277718"}
                }
                : new String[][] {
                    {"HeartBeat_UsesGSToken", "03299258"},
                    {"GetCatalog_UsesGSToken", "032995b0"},
                    {"SessionRestart_UsesGSToken", "03299710"},
                    {"GetBalance_UsesGSToken", "03299870"}
                };
            for (String[] predicateSlot : tokenPredicateSlots) {
                Address slotAddress = toAddr(predicateSlot[1]);
                long pointer = currentProgram.getMemory().getLong(slotAddress);
                Address predicateAddress = toAddr(Long.toUnsignedString(pointer, 16));
                Function predicate = currentProgram.getFunctionManager().getFunctionAt(predicateAddress);
                if (predicate == null) predicate = currentProgram.getFunctionManager().getFunctionContaining(predicateAddress);
                if (predicate == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(predicateAddress);
                    if (block != null && block.isExecute()) {
                        try {
                            predicate = createFunction(predicateAddress, null);
                        } catch (Exception ex) {
                            println("TRANSACTION_TOKEN_PREDICATE_FORCE_FUNCTION_FAILED " +
                                predicateSlot[0] + " " + ex.getMessage());
                        }
                    }
                }
                println("TRANSACTION_TOKEN_PREDICATE_SLOT " + predicateSlot[0] +
                    " slot=" + slotAddress + " pointer=0x" +
                    Long.toUnsignedString(pointer, 16) + " function=" +
                    (predicate == null ? "<no_function>" : predicate.getName()));
                if (predicate == null) {
                    funcs.write("\\n/* TRANSACTION_TOKEN_PREDICATE_MISSING " +
                        predicateSlot[0] + " slot=" + slotAddress + " pointer=0x" +
                        Long.toUnsignedString(pointer, 16) + " */\\n");
                } else {
                    funcs.write("\\n/* TRANSACTION_TOKEN_PREDICATE " + predicateSlot[0] +
                        " slot=" + slotAddress + " target=" + predicateAddress + " */\\n");
                    decompile(predicate, "TRANSACTION_TOKEN_PREDICATE_" + predicateSlot[0], funcs, emitted);
                }
            }

            // Resolve the callback function pointers installed in TLS context +0xb8.
            // The initializer selects one of two global pointer slots according to *param_2 == -2.
            String[][] tlsCallbackSlots = programName.contains("e161")
                ? new String[][] {
                    {"HTTP_TLS_CALLBACK_DEFAULT", "032c76e8"},
                    {"HTTP_TLS_CALLBACK_ALTERNATE", "032c7700"}
                }
                : new String[][] {
                    {"HTTP_TLS_CALLBACK_DEFAULT", "032e9b40"},
                    {"HTTP_TLS_CALLBACK_ALTERNATE", "032e9b58"}
                };
            for (String[] callbackSlot : tlsCallbackSlots) {
                Address slotAddress = toAddr(callbackSlot[1]);
                long pointer = currentProgram.getMemory().getLong(slotAddress);
                Address callbackAddress = toAddr(Long.toUnsignedString(pointer, 16));
                Function callback = currentProgram.getFunctionManager().getFunctionAt(callbackAddress);
                if (callback == null) callback = currentProgram.getFunctionManager().getFunctionContaining(callbackAddress);
                if (callback == null) {
                    ghidra.program.model.mem.MemoryBlock callbackBlock = currentProgram.getMemory().getBlock(callbackAddress);
                    if (callbackBlock != null && callbackBlock.isExecute()) {
                        try {
                            callback = createFunction(callbackAddress, null);
                        } catch (Exception ex) {
                            println("HTTP_TLS_CALLBACK_FORCE_FUNCTION_FAILED " + callbackSlot[0] + " " + ex.getMessage());
                        }
                    }
                }
                println("HTTP_TLS_CALLBACK_SLOT " + callbackSlot[0] + " slot=" + slotAddress +
                    " pointer=0x" + Long.toUnsignedString(pointer, 16) + " function=" +
                    (callback == null ? "<no_function>" : callback.getName()));
                if (callback == null) {
                    funcs.write("\\n/* HTTP_TLS_CALLBACK_MISSING " + callbackSlot[0] + " slot=" + slotAddress +
                        " pointer=0x" + Long.toUnsignedString(pointer, 16) + " */\\n");
                } else {
                    funcs.write("\\n/* HTTP_TLS_CALLBACK " + callbackSlot[0] + " slot=" + slotAddress +
                        " target=" + callbackAddress + " */\\n");
                    decompile(callback, "HTTP_TLS_CALLBACK_" + callbackSlot[0], funcs, emitted);
                }
            }
        }
        println("TRANSACTION_SPECIFIC_FUNCTIONS_EXPORTED " + transactionSpecificFunctionOutput.getAbsolutePath());

        // Export direct callsites of rlInit so the runtime rlTitleId* argument source can
        // be traced. The config value itself is copied inside rlInit; its creator is not
        // visible from the current global-consumer export alone.
        String rlInitAddressText = programName.contains("e161") ? "02d43ac4" : "02d648e0";
        File rlInitCallerXrefOutput = new File(parent, "ros-rlinit-callers.tsv");
        File rlInitCallerFunctionOutput = new File(parent, "ros-rlinit-callers.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter writer = new BufferedWriter(new FileWriter(rlInitCallerXrefOutput, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(rlInitCallerFunctionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            writer.write("program\ttarget_address\tcallsite\tcaller\treference_type\n");
            funcs.write("/* Direct callsites of rage::rlInit; Ghidra pseudocode, not original source. */\n");
            Address rlInitAddress = toAddr(rlInitAddressText);
            ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(rlInitAddress);
            int callCount = 0;
            while (refs.hasNext() && !monitor.isCancelled()) {
                Reference ref = refs.next();
                Address from = ref.getFromAddress();
                Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                String ownerName = owner == null ? "<no_function>" : owner.getName();
                writer.write(programName + "\t" + rlInitAddress + "\t" + from + "\t" +
                    ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                    ref.getReferenceType().getName() + "\n");
                if (ref.getReferenceType().isCall() && owner != null) {
                    callCount++;
                    funcs.write("\n/* RL_INIT_CALLER_DECOMPILE_SKIPPED " + owner.getEntryPoint() +
                        " " + owner.getName() + "; focused instruction window exported separately. */\n");
                }
            }
            println("RL_INIT_CALLERS_EXPORTED " + rlInitAddress + " callsites=" + callCount);
        }
        File rlInitCallerInstructionOutput = new File(parent, "ros-rlinit-caller-instruction-windows.tsv");
        try (BufferedWriter instructions = new BufferedWriter(
                new FileWriter(rlInitCallerInstructionOutput, StandardCharsets.UTF_8))) {
            instructions.write("program\tlabel\taddress\tinstruction\n");
            if (programName.contains("e161")) {
                exportInstructionWindow("025813b0", "RL_INIT_CALLER_E161", instructions);
            } else {
                exportInstructionWindow("0259ea40", "RL_INIT_CALLER_E173", instructions);
            }
        }
        File rlInitCallerFullRangeOutput = new File(parent, "ros-rlinit-caller-full-instruction-ranges.tsv");
        try (BufferedWriter instructions = new BufferedWriter(
                new FileWriter(rlInitCallerFullRangeOutput, StandardCharsets.UTF_8))) {
            instructions.write("program\tlabel\taddress\tinstruction\n");
            if (programName.contains("e161")) {
                exportFunctionInstructionRange("02580b6c", "02581800", "RL_INIT_CALLER_FULL_E161", instructions);
            } else {
                exportFunctionInstructionRange("0259e1fc", "0259ee00", "RL_INIT_CALLER_FULL_E173", instructions);
            }
        }
        File httpChunkDispatchInstructions = new File(parent, "ros-http-chunk-dispatch-instructions.tsv");
        try (BufferedWriter instructions = new BufferedWriter(
                new FileWriter(httpChunkDispatchInstructions, StandardCharsets.UTF_8))) {
            instructions.write("program\tlabel\taddress\tinstruction\n");
            if (programName.contains("e161")) {
                exportFunctionInstructionRange("02d02518", "02d02660", "HTTP_CHUNK_DISPATCH_E161", instructions);
            } else {
                exportFunctionInstructionRange("02d23334", "02d2347c", "HTTP_CHUNK_DISPATCH_E173", instructions);
            }
        }
        File rsonStringInstructions = new File(parent, "ros-rson-string-instructions.tsv");
        try (BufferedWriter instructions = new BufferedWriter(
                new FileWriter(rsonStringInstructions, StandardCharsets.UTF_8))) {
            instructions.write("program\tlabel\taddress\tinstruction\n");
            if (programName.contains("e161")) {
                exportFunctionInstructionRange("028aba08", "028abc38", "RSON_STRING_HELPER_E161", instructions);
                exportFunctionInstructionRange("007f9274", "007f92c0", "RSON_STRING_FORMAT_WRAPPER_E161", instructions);
            } else {
                exportFunctionInstructionRange("028c9b44", "028c9d6c", "RSON_STRING_HELPER_E173", instructions);
                exportFunctionInstructionRange("007ff494", "007ff540", "RSON_STRING_FORMAT_WRAPPER_E173", instructions);
            }
        }

        // Export the low-level helpers used by the recovered GameTransactions RsonWriter
        // serializers. Inspect their bodies before asserting any wire encoding (e.g. JSON).
        String[][] rsonWriterHelperTargets = programName.contains("e161")
            ? new String[][] {
                {"RsonWriter_ContainerStart", "028aae30"},
                {"RsonWriter_ContainerFinish", "028ab134"},
                {"RsonWriter_WriteNamedValueA", "028ab7c4"},
                {"RsonWriter_WriteNamedValueString", "028aba08"},
                {"RsonWriter_WriteNamedValueB", "028abc4c"}
            }
            : new String[][] {
                {"RsonWriter_ContainerStart", "028c8f6c"},
                {"RsonWriter_ContainerFinish", "028c9270"},
                {"RsonWriter_WriteNamedValueA", "028c9900"},
                {"RsonWriter_WriteNamedValueString", "028c9b44"},
                {"RsonWriter_WriteNamedValueB", "028c9d88"}
            };
        File rsonWriterHelperOutput = new File(parent, "ros-rsonwriter-helper-functions.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter funcs = new BufferedWriter(new FileWriter(rsonWriterHelperOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            funcs.write("/* RsonWriter helpers called by GameTransactions serializers; Ghidra pseudocode, not original source. */\n");
            for (String[] targetInfo : rsonWriterHelperTargets) {
                Address address = toAddr(targetInfo[1]);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) {
                        try {
                            function = createFunction(address, null);
                        } catch (Exception ex) {
                            println("RSON_WRITER_HELPER_FORCE_FUNCTION_FAILED " + targetInfo[0] + " " + ex.getMessage());
                        }
                    }
                }
                if (function == null) {
                    funcs.write("\n/* RSON_WRITER_HELPER_MISSING " + targetInfo[0] + " " + targetInfo[1] + " */\n");
                    println("RSON_WRITER_HELPER_MISSING " + targetInfo[0] + " " + targetInfo[1]);
                } else {
                    decompile(function, "RSON_WRITER_HELPER_" + targetInfo[0], funcs, emitted);
                }
            }
        }
        println("RSON_WRITER_HELPERS_EXPORTED " + rsonWriterHelperOutput.getAbsolutePath());

        // Export the request-header helpers used by the shared GameTransactions request config.
        // The Configure form-urlencoded branch uses the first Content-Type helper and only falls
        // back to the second on failure; ApplyServiceTokenHeader calls the Authorization helper.
        // Decompile bodies before assigning replacement/append or wire-serialization semantics.
        String[][] requestHeaderHelperTargets = programName.contains("e161")
            ? new String[][] {
                {"ContentTypeHeaderHelperA", "02cfc5ec"},
                {"ContentTypeHeaderHelperB", "02cfc6b8"},
                {"AuthorizationHeaderHelper", "02cfca04"}
            }
            : new String[][] {
                {"ContentTypeHeaderHelperA", "02d1d408"},
                {"ContentTypeHeaderHelperB", "02d1d4d4"},
                {"AuthorizationHeaderHelper", "02d1d820"}
            };
        File requestHeaderHelperOutput = new File(parent, "ros-http-header-helper-functions.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter funcs = new BufferedWriter(new FileWriter(requestHeaderHelperOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            funcs.write("/* GameTransactions request-header helpers; Ghidra pseudocode, not original source. */\n");
            for (String[] targetInfo : requestHeaderHelperTargets) {
                Address address = toAddr(targetInfo[1]);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) function = currentProgram.getFunctionManager().getFunctionContaining(address);
                if (function == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(address);
                    if (block != null && block.isExecute()) {
                        try {
                            function = createFunction(address, null);
                        } catch (Exception ex) {
                            println("HTTP_HEADER_HELPER_FORCE_FUNCTION_FAILED " + targetInfo[0] + " " + ex.getMessage());
                        }
                    }
                }
                if (function == null) {
                    funcs.write("\n/* HTTP_HEADER_HELPER_MISSING " + targetInfo[0] + " " + targetInfo[1] + " */\n");
                    println("HTTP_HEADER_HELPER_MISSING " + targetInfo[0] + " " + targetInfo[1]);
                } else {
                    decompile(function, "HTTP_HEADER_HELPER_" + targetInfo[0], funcs, emitted);
                }
            }
        }
        println("HTTP_HEADER_HELPERS_EXPORTED " + requestHeaderHelperOutput.getAbsolutePath());
        // Export the GetCatalog static work-item vtable discovered in the queue initializer.
        String catalogWorkItemVtableAddress = programName.contains("e161") ? "03275dd0" : "03297f28";
        File catalogWorkItemVtableOutput = new File(parent, "ros-getcatalog-work-item-vtable.tsv");
        File catalogWorkItemVtableFunctionOutput = new File(parent, "ros-getcatalog-work-item-vtable-functions.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter tableWriter = new BufferedWriter(new FileWriter(catalogWorkItemVtableOutput, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(catalogWorkItemVtableFunctionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            tableWriter.write("program\tvtable_address_point\tbyte_offset\tslot_index\tcell_address\traw_value\tpointer_symbol\tpointer_function\n");
            funcs.write("/* GetCatalog static work-item vtable targets; Ghidra pseudocode, not original source. */\n");
            Address addressPoint = toAddr(catalogWorkItemVtableAddress);
            for (int slot = -2; slot < 17; slot++) {
                long byteOffset = slot * 8L;
                Address cell = addressPoint.add(byteOffset);
                if (!currentProgram.getMemory().contains(cell) || !currentProgram.getMemory().contains(cell.add(7))) continue;
                long pointer = currentProgram.getMemory().getLong(cell);
                String rawValue = "0x" + Long.toUnsignedString(pointer, 16);
                String pointerSymbolName = "";
                String pointerFunctionName = "";
                Function targetFunction = null;
                boolean executableTarget = false;
                if (pointer != 0L) {
                    Address targetAddress = toAddr(Long.toUnsignedString(pointer, 16));
                    Symbol targetSymbol = currentProgram.getSymbolTable().getPrimarySymbol(targetAddress);
                    if (targetSymbol != null) pointerSymbolName = targetSymbol.getName(true);
                    ghidra.program.model.mem.MemoryBlock targetBlock = currentProgram.getMemory().getBlock(targetAddress);
                    executableTarget = targetBlock != null && targetBlock.isExecute();
                    targetFunction = currentProgram.getFunctionManager().getFunctionAt(targetAddress);
                    if (targetFunction == null) targetFunction = currentProgram.getFunctionManager().getFunctionContaining(targetAddress);
                    if (targetFunction == null && executableTarget) targetFunction = createFunction(targetAddress, null);
                    if (targetFunction != null) pointerFunctionName = targetFunction.getName();
                } else {
                    pointerSymbolName = "<null>";
                }
                tableWriter.write(programName + "\t" + catalogWorkItemVtableAddress + "\t" + byteOffset + "\t" + slot + "\t" + cell + "\t" + rawValue + "\t" + pointerSymbolName.replace("\t", " ") + "\t" + pointerFunctionName.replace("\t", " ") + "\n");
                if (targetFunction != null && executableTarget) decompile(targetFunction, "GETCATALOG_WORK_ITEM_VTABLE_SLOT_" + slot, funcs, emitted);
            }
        }
        println("GETCATALOG_WORK_ITEM_VTABLE_EXPORTED " + catalogWorkItemVtableOutput.getAbsolutePath());
        println("GETCATALOG_WORK_ITEM_VTABLE_FUNCTIONS_EXPORTED " + catalogWorkItemVtableFunctionOutput.getAbsolutePath());
        // Export the HTTP-base secondary vtable installed at rlHttpTask +0x7c0.
        // This address point is assigned by the credential and per-service HTTP child constructors.
        String httpBaseVtableAddress = programName.contains("e161") ? "0329d0b0" : "032bf208";
        File httpBaseVtableOutput = new File(parent, "ros-http-task-base-vtable.tsv");
        File httpBaseVtableFunctionOutput = new File(parent, "ros-http-task-base-vtable-functions.c");
        emitted = new LinkedHashSet<>();
        try (BufferedWriter tableWriter = new BufferedWriter(new FileWriter(httpBaseVtableOutput, StandardCharsets.UTF_8));
             BufferedWriter funcs = new BufferedWriter(new FileWriter(httpBaseVtableFunctionOutput, StandardCharsets.UTF_8))) {
            functionWriter = funcs;
            tableWriter.write("program\tvtable_address_point\tbyte_offset\tslot_index\tcell_address\traw_value\tpointer_symbol\tpointer_function\n");
            funcs.write("/* HTTP-base secondary-vtable targets installed at rlHttpTask +0x7c0; Ghidra pseudocode, not original source. */\n");
            Address addressPoint = toAddr(httpBaseVtableAddress);
            for (int slot = -2; slot < 40; slot++) {
                long byteOffset = slot * 8L;
                Address cell = addressPoint.add(byteOffset);
                if (!currentProgram.getMemory().contains(cell) || !currentProgram.getMemory().contains(cell.add(7))) continue;
                long pointer = currentProgram.getMemory().getLong(cell);
                String rawValue = "0x" + Long.toUnsignedString(pointer, 16);
                String pointerSymbolName = "";
                String pointerFunctionName = "";
                Function targetFunction = null;
                boolean executableTarget = false;
                if (pointer != 0L) {
                    Address targetAddress = toAddr(Long.toUnsignedString(pointer, 16));
                    Symbol targetSymbol = currentProgram.getSymbolTable().getPrimarySymbol(targetAddress);
                    if (targetSymbol != null) pointerSymbolName = targetSymbol.getName(true);
                    ghidra.program.model.mem.MemoryBlock targetBlock = currentProgram.getMemory().getBlock(targetAddress);
                    executableTarget = targetBlock != null && targetBlock.isExecute();
                    targetFunction = currentProgram.getFunctionManager().getFunctionAt(targetAddress);
                    if (targetFunction == null) targetFunction = currentProgram.getFunctionManager().getFunctionContaining(targetAddress);
                    if (targetFunction == null && executableTarget) targetFunction = createFunction(targetAddress, null);
                    if (targetFunction != null) pointerFunctionName = targetFunction.getName();
                } else {
                    pointerSymbolName = "<null>";
                }
                tableWriter.write(programName + "\t" + httpBaseVtableAddress + "\t" + byteOffset + "\t" + slot + "\t" + cell + "\t" + rawValue + "\t" + pointerSymbolName.replace("\t", " ") + "\t" + pointerFunctionName.replace("\t", " ") + "\n");
                if (targetFunction != null && executableTarget) decompile(targetFunction, "HTTP_BASE_VTABLE_SLOT_" + slot, funcs, emitted);
            }
            // Narrow follow-up targets: task lifecycle Start/Update, GetCatalog body predicate,
            // and the formatter used by RsonWriter string-valued members.
            String[][] focusedTargets = programName.contains("e161")
                ? new String[][] {
                    {"027b3bac", "HTTP_TASK_START"},
                    {"027b3c38", "HTTP_TASK_UPDATE"},
                    {"02cfc1f0", "HTTP_REQUEST_START_STATUS_CHECK"},
                    {"02cfb8e8", "HTTP_REQUEST_START_INIT"},
                    {"02cfe304", "HTTP_REQUEST_UPDATE_POLL"},
                    {"02cff1c4", "HTTP_REQUEST_POLL_STATE6_HELPER"},
                    {"02cffac4", "HTTP_REQUEST_POLL_STATE1_HELPER"},
                    {"02cfedec", "HTTP_REQUEST_POLL_STATE4_HELPER"},
                    {"02cff88c", "HTTP_REQUEST_POLL_STATE78_HELPER"},
                    {"02d01c4c", "HTTP_REQUEST_POLL_STATE2_HELPER"},
                    {"02d02b08", "HTTP_REQUEST_POLL_STATE45_HELPER"},
                    {"02d0033c", "HTTP_REQUEST_POLL_FINAL_HELPER"},
                    {"02d00540", "HTTP_REQUEST_POLL_STATE5_HELPER"},
                    {"02d00054", "HTTP_REQUEST_HEADER_LOOKUP"},
                    {"02d0239c", "HTTP_REQUEST_BUFFER_DISPATCH"},
                    {"02cfbc9c", "HTTP_REQUEST_HANDLE_RELEASE_HELPER"},
                    {"02d21650", "HTTP_ASYNC_REQUEST_MANAGER_SUBMIT"},
                    {"02d214f0", "HTTP_STATE4_CONNECTION_PREPARE_CANDIDATE"},
                    {"02d22084", "HTTP_TCP_WORKER_CALLBACK_ENTRY"},
                    {"02d02518", "HTTP_BODY_SEGMENT_DISPATCH"},
                    {"02d01a10", "HTTP_BODY_CHUNK_FINALIZE"},
                    {"00b8a150", "HTTP_CHUNK_PREFIX_FORMAT"},
                    {"02e8ba98", "HTTP_SECURE_TRANSPORT_WRITE"},
                    {"02e8bdc8", "HTTP_SECURE_TRANSPORT_READ"},
                    {"02e840e0", "HTTP_TLS_WRITE_FEED"},
                    {"02e83ecc", "HTTP_TLS_WRITE_RECORD_PREPARE"},
                    {"02e84a58", "HTTP_TLS_WRITE_FLUSH"},
                    {"02e7c134", "HTTP_TLS_HANDSHAKE_HELPER"},
                    {"02e87e74", "HTTP_TLS_READ_DECODE"},
                    {"02e80194", "HTTP_TLS_CONNECTION_OBJECT_INIT"},
                    {"02e7bbd0", "HTTP_TLS_CONTEXT_FACTORY"},
                    {"02e7f000", "HTTP_TLS_CONTEXT_OBJECT_INIT"},
                    {"02e7f44c", "HTTP_TLS_CONTEXT_OBJECT_CLEANUP"},
                    {"02e7d008", "HTTP_TLS_CONTEXT_PROFILE_DATA_LOAD"},
                    {"02e82d58", "HTTP_TLS_CONNECTION_OBJECT_CLEANUP"},
                    {"02d22228", "HTTP_PENDING_OP_UNRESOLVED_XREF_READ"},
                    {"02d222a8", "HTTP_PENDING_OP_UNRESOLVED_XREF_WRITE"},
                    {"02d2215c", "HTTP_WORKER_COORDINATOR_UNRESOLVED_XREF"},
                    {"02d06ab4", "HTTP_PENDING_OP_INIT_MUTEX_SETUP"},
                    {"02d06af0", "HTTP_PENDING_OP_INIT_QUEUE_SETUP"},
                    {"02d06bbc", "HTTP_WORKER_INIT_COORDINATOR_SETUP"},
                    {"007e9dec", "GETCATALOG_BODY_PREDICATE"},
                    {"027a0bf8", "GETCATALOG_UPDATE_COMPLETION_HELPER"},
                    {"0292868c", "GETCATALOG_ASYNC_CATALOG_QUEUE_SUBMIT"},
                    {"02d8cc70", "RL_TITLE_ID_INPUT_STRUCT_BUILDER"},
                    {"007f9274", "RSON_STRING_FORMAT_WRAPPER"},
                    {"0291c00c", "RSON_VFORMATF_N_CORE"}
                  }
                : new String[][] {
                    {"027d1cc4", "HTTP_TASK_START"},
                    {"027d1d50", "HTTP_TASK_UPDATE"},
                    {"02d1d00c", "HTTP_REQUEST_START_STATUS_CHECK"},
                    {"02d1c704", "HTTP_REQUEST_START_INIT"},
                    {"02d1f120", "HTTP_REQUEST_UPDATE_POLL"},
                    {"02d1ffe0", "HTTP_REQUEST_POLL_STATE6_HELPER"},
                    {"02d208e0", "HTTP_REQUEST_POLL_STATE1_HELPER"},
                    {"02d1fc08", "HTTP_REQUEST_POLL_STATE4_HELPER"},
                    {"02d206a8", "HTTP_REQUEST_POLL_STATE78_HELPER"},
                    {"02d22a68", "HTTP_REQUEST_POLL_STATE2_HELPER"},
                    {"02d23924", "HTTP_REQUEST_POLL_STATE45_HELPER"},
                    {"02d21158", "HTTP_REQUEST_POLL_FINAL_HELPER"},
                    {"02d2135c", "HTTP_REQUEST_POLL_STATE5_HELPER"},
                    {"02d20e70", "HTTP_REQUEST_HEADER_LOOKUP"},
                    {"02d231b8", "HTTP_REQUEST_BUFFER_DISPATCH"},
                    {"02d1cab8", "HTTP_REQUEST_HANDLE_RELEASE_HELPER"},
                    {"02d4246c", "HTTP_ASYNC_REQUEST_MANAGER_SUBMIT"},
                    {"02d4230c", "HTTP_STATE4_CONNECTION_PREPARE_CANDIDATE"},
                    {"02d42ea0", "HTTP_TCP_WORKER_CALLBACK_ENTRY"},
                    {"02d23334", "HTTP_BODY_SEGMENT_DISPATCH"},
                    {"02d2282c", "HTTP_BODY_CHUNK_FINALIZE"},
                    {"00b9037c", "HTTP_CHUNK_PREFIX_FORMAT"},
                    {"02eadb50", "HTTP_SECURE_TRANSPORT_WRITE"},
                    {"02eade80", "HTTP_SECURE_TRANSPORT_READ"},
                    {"02ea6198", "HTTP_TLS_WRITE_FEED"},
                    {"02ea5f84", "HTTP_TLS_WRITE_RECORD_PREPARE"},
                    {"02ea6b10", "HTTP_TLS_WRITE_FLUSH"},
                    {"02e9e1ec", "HTTP_TLS_HANDSHAKE_HELPER"},
                    {"02ea9f2c", "HTTP_TLS_READ_DECODE"},
                    {"02ea224c", "HTTP_TLS_CONNECTION_OBJECT_INIT"},
                    {"02e9dc88", "HTTP_TLS_CONTEXT_FACTORY"},
                    {"02ea10b8", "HTTP_TLS_CONTEXT_OBJECT_INIT"},
                    {"02ea1504", "HTTP_TLS_CONTEXT_OBJECT_CLEANUP"},
                    {"02e9f0c0", "HTTP_TLS_CONTEXT_PROFILE_DATA_LOAD"},
                    {"02ea4e10", "HTTP_TLS_CONNECTION_OBJECT_CLEANUP"},
                    {"02d43044", "HTTP_PENDING_OP_UNRESOLVED_XREF_READ"},
                    {"02d430c4", "HTTP_PENDING_OP_UNRESOLVED_XREF_WRITE"},
                    {"02d42f78", "HTTP_WORKER_COORDINATOR_UNRESOLVED_XREF"},
                    {"02d278d0", "HTTP_PENDING_OP_INIT_MUTEX_SETUP"},
                    {"02d2790c", "HTTP_PENDING_OP_INIT_QUEUE_SETUP"},
                    {"02d279d8", "HTTP_WORKER_INIT_COORDINATOR_SETUP"},
                    {"007f000c", "GETCATALOG_BODY_PREDICATE"},
                    {"027bebb4", "GETCATALOG_UPDATE_COMPLETION_HELPER"},
                    {"029467c8", "GETCATALOG_ASYNC_CATALOG_QUEUE_SUBMIT"},
                    {"02dada8c", "RL_TITLE_ID_INPUT_STRUCT_BUILDER"},
                    {"007ff494", "RSON_STRING_FORMAT_WRAPPER"},
                    {"0293a148", "RSON_VFORMATF_N_CORE"}
                  };
            for (String[] targetInfo : focusedTargets) {
                Address targetAddress = toAddr(targetInfo[0]);
                Function targetFunction = currentProgram.getFunctionManager().getFunctionAt(targetAddress);
                if (targetFunction == null) targetFunction = currentProgram.getFunctionManager().getFunctionContaining(targetAddress);
                if (targetFunction == null) {
                    ghidra.program.model.mem.MemoryBlock block = currentProgram.getMemory().getBlock(targetAddress);
                    if (block != null && block.isExecute()) targetFunction = createFunction(targetAddress, null);
                }
                if (targetFunction == null) {
                    funcs.write("\n/* FOCUSED_TARGET_MISSING " + targetInfo[0] + " " + targetInfo[1] + " */\n");
                    println("FOCUSED_TARGET_MISSING " + targetInfo[0] + " " + targetInfo[1]);
                } else if (targetFunction.getName().startsWith("_INIT_")) {
                    // Static initializers can span large compiler-generated regions and time out.
                    // Keep their XREF rows, but do not let an initializer body block focused HTTP exports.
                    println("FOCUSED_TARGET_REFERENCE_ONLY " + targetInfo[0] + " " + targetInfo[1]
                        + " owner=" + targetFunction.getName());
                } else {
                    decompile(targetFunction, targetInfo[1], funcs, emitted);
                }
            }
            // Recover the response-code-to-transaction-event mapper by both function
            // and full symbol names; its address differs between the e161/e173 payloads.
            int responseErrorMapperCount = 0;
            FunctionIterator responseErrorFunctions = currentProgram.getFunctionManager().getFunctions(true);
            while (responseErrorFunctions.hasNext() && !monitor.isCancelled()) {
                Function function = responseErrorFunctions.next();
                if (function.getName().contains("GetTransactionEventErrorCode")) {
                    println("HTTP_RESPONSE_ERROR_CODE_MAPPER_FOUND function=" + function.getName()
                        + " address=" + function.getEntryPoint());
                    decompile(function, "HTTP_RESPONSE_ERROR_CODE_MAPPER", funcs, emitted);
                    responseErrorMapperCount++;
                }
            }
            SymbolIterator responseErrorSymbols = currentProgram.getSymbolTable().getAllSymbols(true);
            while (responseErrorSymbols.hasNext() && !monitor.isCancelled()) {
                Symbol symbol = responseErrorSymbols.next();
                String fullName = symbol.getName(true);
                if (!fullName.contains("GetTransactionEventErrorCode")) continue;
                println("HTTP_RESPONSE_ERROR_CODE_MAPPER_SYMBOL " + fullName
                    + " address=" + symbol.getAddress());
                Function function = currentProgram.getFunctionManager().getFunctionAt(symbol.getAddress());
                if (function == null) {
                    function = currentProgram.getFunctionManager().getFunctionContaining(symbol.getAddress());
                }
                if (function != null) {
                    decompile(function, "HTTP_RESPONSE_ERROR_CODE_MAPPER_SYMBOL", funcs, emitted);
                    responseErrorMapperCount++;
                }
            }
            println("HTTP_RESPONSE_ERROR_CODE_MAPPER_TARGET_COUNT " + responseErrorMapperCount);
            if (responseErrorMapperCount == 0) {
                funcs.write("\\n/* HTTP_RESPONSE_ERROR_CODE_MAPPER_NOT_FOUND */\\n");
            }
            File httpProtocolConstantsOutput = new File(parent, "ros-http-protocol-constants.tsv");
            try (BufferedWriter constants = new BufferedWriter(
                    new FileWriter(httpProtocolConstantsOutput, StandardCharsets.UTF_8))) {
                constants.write("program\tlabel\taddress\tbytes_hex\tprintable_ascii\n");
                if (programName.contains("e161")) {
                    exportCStringBytes("0019a195", "HTTP_CHUNK_END_PREFIX", constants);
                    exportCStringBytes("0019b3fe", "RSON_CONTAINER_PREFIX_A", constants);
                    exportCStringBytes("001936e6", "RSON_CONTAINER_PREFIX_B", constants);
                } else {
                    exportCStringBytes("0019ad1d", "HTTP_CHUNK_END_PREFIX", constants);
                    exportCStringBytes("0019bf86", "RSON_CONTAINER_PREFIX_A", constants);
                    exportCStringBytes("0019421a", "RSON_CONTAINER_PREFIX_B", constants);
                }
            }
            println("HTTP_PROTOCOL_CONSTANTS_EXPORTED " + httpProtocolConstantsOutput.getAbsolutePath());
            // Trace consumers of the TCP pending-operation queue and its worker coordinator.
            // The named globals are looked up from Ghidra symbols; coordinator globals are
            // independently recovered from the e161/e173 manager-submit decompilations.
            String[][] pendingRuntimeGlobals = programName.contains("e161")
                ? new String[][] {
                    {"0478f970", "HTTP_WORKER_COORDINATOR_GLOBAL"},
                    {"0338c068", "HTTP_WORKER_THREAD_HANDLE_GLOBAL"},
                    {"0465f7c0", "HTTP_ASYNC_SUBSYSTEM_INITIALIZED_FLAG"},
                    {"0465f798", "HTTP_ASYNC_SUBSYSTEM_MUTEX"},
                    {"0465f7c4", "HTTP_ASYNC_SUBSYSTEM_SHUTDOWN_STATE"}
                  }
                : new String[][] {
                    {"047c4d70", "HTTP_WORKER_COORDINATOR_GLOBAL"},
                    {"033ae9a8", "HTTP_WORKER_THREAD_HANDLE_GLOBAL"},
                    {"04694bc0", "HTTP_ASYNC_SUBSYSTEM_INITIALIZED_FLAG"},
                    {"04694b98", "HTTP_ASYNC_SUBSYSTEM_MUTEX"},
                    {"04694bc4", "HTTP_ASYNC_SUBSYSTEM_SHUTDOWN_STATE"}
                  };
            File pendingOpXrefOutput = new File(parent, "ros-http-pending-op-xrefs.tsv");
            File pendingOpFunctionOutput = new File(parent, "ros-http-pending-op-xref-functions.c");
            try (BufferedWriter pendingXrefs = new BufferedWriter(
                        new FileWriter(pendingOpXrefOutput, StandardCharsets.UTF_8));
                 BufferedWriter pendingFunctions = new BufferedWriter(
                        new FileWriter(pendingOpFunctionOutput, StandardCharsets.UTF_8))) {
                pendingXrefs.write("program\ttarget_address\ttarget_symbol\tfrom_address\tfrom_function\treference_type\n");
                pendingFunctions.write("/* XREF owners of TCP pending-operation and worker-coordinator globals; Ghidra pseudocode, not original source. */\n");
                Set<String> pendingEmitted = new LinkedHashSet<>();
                Set<String> pendingTargets = new LinkedHashSet<>();

                for (String[] runtimeGlobal : pendingRuntimeGlobals) {
                    Address target = toAddr(runtimeGlobal[0]);
                    if (pendingTargets.add(target.toString())) {
                        exportReferenceOwners(target, runtimeGlobal[1], pendingXrefs,
                            pendingFunctions, pendingEmitted);
                    }
                }

                SymbolIterator allSymbols = currentProgram.getSymbolTable().getAllSymbols(true);
                while (allSymbols.hasNext() && !monitor.isCancelled()) {
                    Symbol symbol = allSymbols.next();
                    String rawName = symbol.getName();
                    String demangledName = symbol.getName(true);
                    boolean pendingQueueSymbol =
                        rawName.contains("sm_PendingOpList") || demangledName.contains("sm_PendingOpList");
                    boolean pendingMutexSymbol =
                        rawName.contains("s_CsPendingOpsList") || demangledName.contains("s_CsPendingOpsList");
                    if (!pendingQueueSymbol && !pendingMutexSymbol) continue;
                    Address target = symbol.getAddress();
                    if (!pendingTargets.add(target.toString())) continue;
                    String targetLabel = pendingQueueSymbol ? "sm_PendingOpList" : "s_CsPendingOpsList";
                    exportReferenceOwners(target, targetLabel, pendingXrefs, pendingFunctions, pendingEmitted);
                }
            }
            println("HTTP_PENDING_OP_XREFS_EXPORTED " + pendingOpXrefOutput.getAbsolutePath());
            println("HTTP_PENDING_OP_FUNCTIONS_EXPORTED " + pendingOpFunctionOutput.getAbsolutePath());

            // Trace the asynchronous GetCatalog raw-response queue and its static work item.
            // Queue/work-item addresses are recovered independently in each payload.
            String[][] catalogQueueGlobals = programName.contains("e161")
                ? new String[][] {
                    {"03eec238", "GETCATALOG_WORK_QUEUE_GLOBAL"},
                    {"03eeb190", "GETCATALOG_WORK_ITEM_BASE"},
                    {"03eeb198", "GETCATALOG_WORK_ITEM_STATE"},
                    {"03eeb1b8", "GETCATALOG_RAW_BUFFER_POINTER"},
                    {"03eeb1c0", "GETCATALOG_RAW_BUFFER_LENGTH"},
                    {"03eeb1c4", "GETCATALOG_WORK_ITEM_FIELD_34"}
                  }
                : new String[][] {
                    {"03f17930", "GETCATALOG_WORK_QUEUE_GLOBAL"},
                    {"03f16860", "GETCATALOG_WORK_ITEM_BASE"},
                    {"03f16868", "GETCATALOG_WORK_ITEM_STATE"},
                    {"03f16888", "GETCATALOG_RAW_BUFFER_POINTER"},
                    {"03f16890", "GETCATALOG_RAW_BUFFER_LENGTH"},
                    {"03f16894", "GETCATALOG_WORK_ITEM_FIELD_34"}
                  };
            File catalogQueueXrefOutput = new File(parent, "ros-getcatalog-queue-xrefs.tsv");
            File catalogQueueFunctionOutput = new File(parent, "ros-getcatalog-queue-xref-functions.c");
            try (BufferedWriter catalogXrefs = new BufferedWriter(
                        new FileWriter(catalogQueueXrefOutput, StandardCharsets.UTF_8));
                 BufferedWriter catalogFunctions = new BufferedWriter(
                        new FileWriter(catalogQueueFunctionOutput, StandardCharsets.UTF_8))) {
                catalogXrefs.write("program\ttarget_address\ttarget_label\tfrom_address\tfrom_function\treference_type\n");
                catalogFunctions.write("/* Direct XREF owners of the GetCatalog async queue, work item and copied raw-response buffer; Ghidra pseudocode, not original source. */\n");
                Set<String> catalogEmitted = new LinkedHashSet<>();
                for (String[] catalogGlobal : catalogQueueGlobals) {
                    Address target = toAddr(catalogGlobal[0]);
                    ReferenceIterator refs = currentProgram.getReferenceManager().getReferencesTo(target);
                    int count = 0;
                    while (refs.hasNext() && !monitor.isCancelled()) {
                        Reference ref = refs.next();
                        Address from = ref.getFromAddress();
                        Function owner = currentProgram.getFunctionManager().getFunctionContaining(from);
                        String ownerName = owner == null ? "<no_function>" : owner.getName();
                        catalogXrefs.write(programName + "\t" + target + "\t" + catalogGlobal[1] + "\t" +
                            from + "\t" + ownerName.replace("\t", " ").replace("\n", " ") + "\t" +
                            ref.getReferenceType().getName() + "\n");
                        count++;
                        if (owner != null) {
                            // Static initializers can install the queue worker callback and
                            // work-item vtable; include them rather than filtering them out.
                            decompile(owner, "GETCATALOG_QUEUE_XREF_" + catalogGlobal[1],
                                catalogFunctions, catalogEmitted);
                        }
                    }
                    println("GETCATALOG_QUEUE_XREFS " + catalogGlobal[1] + " " + target +
                        " references=" + count);
                }
            }
            println("GETCATALOG_QUEUE_XREFS_EXPORTED " + catalogQueueXrefOutput.getAbsolutePath());
            println("GETCATALOG_QUEUE_FUNCTIONS_EXPORTED " + catalogQueueFunctionOutput.getAbsolutePath());
            File catalogInitInstructionsOutput = new File(parent, "ros-getcatalog-queue-init-instructions.tsv");
            try (BufferedWriter catalogInitInstructions = new BufferedWriter(
                    new FileWriter(catalogInitInstructionsOutput, StandardCharsets.UTF_8))) {
                catalogInitInstructions.write("program\\tlabel\\taddress\\tinstruction\\n");
                if (programName.contains("e161")) {
                    exportInstructionWindow("027ca6c4", "GETCATALOG_QUEUE_STATIC_INIT", catalogInitInstructions);
                } else {
                    exportInstructionWindow("027e8804", "GETCATALOG_QUEUE_STATIC_INIT", catalogInitInstructions);
                }
            }
            println("GETCATALOG_QUEUE_INIT_INSTRUCTIONS_EXPORTED " + catalogInitInstructionsOutput.getAbsolutePath());
        }
        println("HTTP_BASE_VTABLE_EXPORTED " + httpBaseVtableOutput.getAbsolutePath());
        println("HTTP_BASE_VTABLE_FUNCTIONS_EXPORTED " + httpBaseVtableFunctionOutput.getAbsolutePath());
    }
}
