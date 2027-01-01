package dev.example.fmt;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class FormatMain {
    public static void main(String[] args) throws IOException {
        boolean print = false;
        Path file = null;
        for (String arg : args) {
            switch (arg) {
                case "--print" -> print = true;
                default -> file = Path.of(arg);
            }
        }
        String formatted = Formatter.format(Files.readString(file));
        if (print) {
            System.out.print(formatted);
        } else {
            Files.writeString(file, formatted);
        }
    }
}
