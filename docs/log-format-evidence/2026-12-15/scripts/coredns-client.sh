set -e
apk add -q curl bind-tools >/dev/null
dig @coredns +short example.com A >/dev/null
dig @coredns +short example.org AAAA >/dev/null
dig @coredns +tcp +short example.net A >/dev/null
dig @coredns +dnssec +short example.com A >/dev/null
dig @coredns +short does-not-exist.invalid A >/dev/null || true
dig @$CORE6 +short example.com A >/dev/null
echo done
