// Export exact e161 helpers selected by rlInit for custom/default ROS host initialization.
// Usage: -postScript ExportRosHostInitHelpers.java <output-c>
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;
import java.nio.charset.StandardCharsets;

public class ExportRosHostInitHelpers extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 1) throw new Exception("Missing output C path");
        if (!currentProgram.getName().contains("e161")) {
            throw new Exception("Helper addresses are verified for e161 only");
        }
        File output = new File(args[0]);
        File parent = output.getParentFile();
        if (parent != null && !parent.exists() && !parent.mkdirs()) {
            throw new Exception("Cannot create output directory: " + parent);
        }
        String[] targets = {"02d21dfc", "02d21f40"};
        DecompInterface decompiler = new DecompInterface();
        decompiler.openProgram(currentProgram);
        try (BufferedWriter writer = new BufferedWriter(new FileWriter(output, StandardCharsets.UTF_8))) {
            writer.write("/* Exact helpers selected by rlInit when rosHost is present or absent. */\n");
            for (String value : targets) {
                Address address = toAddr(value);
                Function function = currentProgram.getFunctionManager().getFunctionAt(address);
                if (function == null) {
                    function = currentProgram.getFunctionManager().getFunctionContaining(address);
                }
                if (function == null) {
                    println("HOST_INIT_HELPER_MISSING " + value);
                    continue;
                }
                println("HOST_INIT_HELPER " + value + " " + function.getName());
                DecompileResults result = decompiler.decompileFunction(function, 60, monitor);
                if (result != null && result.decompileCompleted() && result.getDecompiledFunction() != null) {
                    writer.write("\n/* " + function.getEntryPoint() + " " + function.getName() + " */\n");
                    writer.write(result.getDecompiledFunction().getC());
                    writer.write("\n");
                    println("HOST_INIT_HELPER_OK " + function.getEntryPoint());
                } else {
                    println("HOST_INIT_HELPER_FAILED " + value + " " +
                        (result == null ? "null_result" : result.getErrorMessage()));
                }
            }
        }
    }
}
