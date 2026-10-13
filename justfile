build:
    cd xen_lib && cargo build

release:
    cd xen_lib && cargo build -r

release_win:
    cd xen_lib; cargo build -r

update: build
    cp ./xen_lib/target/debug/lib_zen.so ./lib_xen.so

distribute: release
    cp ./xen_lib/target/release/lib_zen.so ./lib_xen.so

distribute_win: release_win
    copy ./xen_lib/target/release/_zen.dll ./lib_xen.pyd

#replace path to your krita executable
start:
    ~/AppImages/krita.appimage ./testing.kra

# run every standalone check (audits, unit tests, pyflakes) — exit 1 on failure
test:
    python3 scripts/run_checks.py
