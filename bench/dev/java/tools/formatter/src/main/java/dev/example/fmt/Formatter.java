package dev.example.fmt;

final class Formatter {
    private Formatter() {}

    static String format(String source) {
        return source.strip().replace("\t", "    ") + "\n";
    }
}
