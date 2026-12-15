set -e
apk add -q curl >/dev/null
for fam in 4 6; do
  curl -$fam -s -o /dev/null -w "envoy ipv$fam get %{http_code}\n" -H 'Host: svc.example.com' http://envoy:10000/
  curl -$fam -s -o /dev/null -w "envoy ipv$fam post %{http_code}\n" -H 'Host: svc.example.com' -d '{"q":1}' http://envoy:10000/v1/items
  curl -$fam -s -o /dev/null -w "envoy ipv$fam unknown-vhost %{http_code}\n" -H 'Host: other.example.net' http://envoy:10000/
done
