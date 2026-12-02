#!/bin/bash
# Run the extracted 'Validate version' script with a stub gh
mkdir -p /tmp/rel/bin /tmp/rel/repo
cat > /tmp/rel/bin/gh <<'EOF'
#!/bin/bash
if [ "$1 $2" = "release view" ]; then
  [ "$3" = "v9.9.9" ] && exit 0
  exit 1
fi
exit 0
EOF
chmod +x /tmp/rel/bin/gh
cd /tmp/rel/repo && git init -q 2>/dev/null; git -c user.email=a@b -c user.name=t commit -q --allow-empty -m x 2>/dev/null; git tag -f v2.0.0 >/dev/null
run() {
  out=$(mktemp); export GITHUB_OUTPUT=$out
  env PATH=/tmp/rel/bin:$PATH "$@" bash /tmp/rel/validate.sh; rc=$?
  echo "[$*] rc=$rc out=$(tr '\n' ' ' < $out)"
}
run EVENT=push GITHUB_REF_NAME=v1.2.3
run EVENT=push GITHUB_REF_NAME=v1.2
run EVENT=workflow_dispatch INPUT_VERSION=1.2
run EVENT=workflow_dispatch INPUT_VERSION=1.2.3
run EVENT=workflow_dispatch INPUT_VERSION=v1.4.0
run EVENT=workflow_dispatch INPUT_VERSION=2.0.0
run EVENT=workflow_dispatch INPUT_VERSION=9.9.9
run EVENT=push GITHUB_REF_NAME=v1.2.3-beta
run EVENT=workflow_dispatch "INPUT_VERSION=1.2.3; rm -rf /"
