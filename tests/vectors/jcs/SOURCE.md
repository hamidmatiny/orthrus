# JCS test vectors

Copied unchanged from `cyberphone/json-canonicalization` (`testdata/input/*.json` and
`testdata/output/*.json`), commit `32a48195b9b20fe67b1795e39e4509f14d860b45`, accessed 2026-12-06.
That repository is the reference implementation set listed in RFC 8785 Appendix G and is licensed
Apache-2.0 (Copyright 2018 Anders Rundgren).

ORTHRUS accepts only integer-valued numbers in canonicalised data (ADR-0001). Vectors whose input
holds a non-integer number, or an integer outside ±(2**53 - 1), must be **rejected**; all others must
reproduce the expected output byte-for-byte.

- https://github.com/cyberphone/json-canonicalization/tree/32a48195b9b20fe67b1795e39e4509f14d860b45/testdata
- https://www.rfc-editor.org/rfc/rfc8785.txt
