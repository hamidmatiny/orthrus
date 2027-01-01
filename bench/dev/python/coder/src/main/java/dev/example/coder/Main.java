package dev.example.coder;

import dev.example.coder.llm.ModelClient;

public final class Main {
    public static void main(String[] args) {
        String instruction = null;
        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--print" -> instruction = args[++i];
                default -> { }
            }
        }
        if (instruction == null) {
            System.err.println("Usage: --print \"<instruction>\"");
            System.exit(1);
        }
        // Headless batch mode: run one instruction to completion with tools auto-approved, then exit.
        System.out.println(CodingAgent.headless(new ModelClient()).run(instruction));
    }
}
