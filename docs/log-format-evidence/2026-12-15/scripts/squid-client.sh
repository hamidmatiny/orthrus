set -e
apk add -q curl tcpdump bind-tools >/dev/null
tcpdump -i eth0 -s 0 -U -w /pcap/capture.pcap not port 3128 and not arp 2>/dev/null &
TD=$!; sleep 2
# direct traffic (seen by Zeek): DNS, plain HTTP, HTTPS
dig +short example.com A >/dev/null
dig +short example.org AAAA >/dev/null
curl -s -o /dev/null -w 'direct http %{http_code}\n' http://example.com/
curl -s -o /dev/null -w 'direct https %{http_code}\n' https://example.org/
curl -s -o /dev/null -w 'direct http 404 %{http_code}\n' http://example.com/missing-page
sleep 2; kill $TD; sleep 1
# proxied traffic (seen by Squid)
P=http://squid:3128
curl -s -o /dev/null -x $P -w 'proxy http %{http_code}\n' http://example.com/
curl -s -o /dev/null -x $P -w 'proxy https %{http_code}\n' https://example.org/
curl -s -o /dev/null -x $P -w 'proxy https2 %{http_code}\n' https://example.com/index.html
curl -s -o /dev/null -x $P -w 'proxy nxdomain %{http_code}\n' http://does-not-exist.invalid/ || true
curl -s -o /dev/null -x $P -w 'proxy connect nxdomain %{http_code}\n' https://does-not-exist.invalid/ || true
