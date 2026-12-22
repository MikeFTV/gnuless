# gnuless

gnuless reads your shell scripts and lists every command option that the Rust coreutils (uutils) shipped by default in Ubuntu 26.04 and 26.10 reject while GNU coreutils accepts, plus `sudo -E`, which sudo-rs does not support.

Ubuntu 26.10 has finished its switch to the Rust coreutils ([discussion](https://news.ycombinator.com/item?id=49696697)). A script that ran for years on GNU coreutils 9.4 can now stop on `ln -d` or `install --debug` with `error: unexpected argument`. The sudo-rs README lists `sudo -E` under "Differences from original sudo" as unsupported, and the [feature request](https://github.com/trifectatechfoundation/sudo-rs/issues/1299) is still open. gnuless finds these spots before a deploy does.

![demo](docs/demo.gif)

![capture](docs/capture.png)

## Install

```
pipx install git+https://github.com/MikeFTV/gnuless
```

`pip install .` from a clone works as well. Python 3.9 or newer, standard library only.

## Use

```
gnuless check script.sh dir/ ...
```

Directories are walked for `*.sh`, `*.bash` and files with a shell shebang. The exit code is 1 when something is found, 0 when the scripts are clean, 2 for a usage error such as a missing or unreadable path. A missing path wins over findings: the exit code is 2 even when other files have problems.

Options: `--json` for machine-readable output, `--color auto|always|never`, and `--table NAME` to pick a measured table by uutils version (`0.10.0`), by Ubuntu release (`26.04`, the default, or `26.10`) or by path to a JSON file. `gnuless tables` lists the bundled ones.

### Example

```
$ gnuless check examples/deploy.sh
examples/deploy.sh:10:4  df -v
    uutils 0.10.0 rejects it (error: unexpected argument '-v' found)
    source: https://github.com/uutils/coreutils/releases/tag/0.10.0
examples/deploy.sh:17:6  sudo -E
    sudo-rs does not support -E (--preserve-env); its README lists it under "Differences from original sudo".
    source: https://github.com/trifectatechfoundation/sudo-rs/issues/1299
    source: https://github.com/trifectatechfoundation/sudo-rs#differences-from-original-sudo
examples/deploy.sh:17:17  install --debug
    uutils 0.10.0 rejects it (error: unexpected argument '--debug' found)
    source: https://github.com/uutils/coreutils/releases/tag/0.10.0
examples/deploy.sh:25:4  ln -d
    uutils 0.10.0 rejects it (error: unexpected argument '-d' found)
    source: https://github.com/uutils/coreutils/releases/tag/0.10.0
examples/deploy.sh:27:4  mv --no-copy
    uutils 0.10.0 rejects it (error: unexpected argument '--no-copy' found)
    source: https://github.com/uutils/coreutils/releases/tag/0.10.0
examples/deploy.sh:30:7  split -u
    uutils 0.10.0 rejects it (error: unexpected argument '-u' found)
    source: https://github.com/uutils/coreutils/releases/tag/0.10.0
examples/deploy.sh:31:27  stat --cached
    uutils 0.10.0 rejects it (error: unexpected argument '--cached' found)
    source: https://github.com/uutils/coreutils/releases/tag/0.10.0
7 problems in 1 file; table uutils 0.10.0 (Ubuntu 26.04), measured 2026-12-15
```

With `--json` each problem carries `file`, `line`, `column`, `command`, `option`, `written` (the text as typed, useful for abbreviated long options), `reason` and `source`.

## How it works

```
 scripts            parser                 table                       report
+--------+    +----------------+    +--------------------------+    +-------------------+
| *.sh   | -> | commands,      | -> | measured on the real     | -> | file:line:col     |
| dirs/  |    | options, ...   |    | uutils binary (per       |    | command option    |
+--------+    +----------------+    | command: GNU options,    |    | reason, source    |
                                    | options it rejects)      |    | exit code 0 or 1  |
                                    +--------------------------+    +-------------------+
```

The parser is a small shell tokenizer. It handles `\` continuations, comments, quotes, here-documents, `;` `&&` `||` `|`, `$( )` and backquotes, and it sees through the prefixes `sudo`, `env`, `VAR=val`, `command`, `exec`, `nohup`, `time` and `timeout`. A path such as `/usr/bin/ls` counts as `ls`. Short options are read as clusters (`-rfv`), and an option that takes a value ends its cluster (`head -n5`). Long options accept `=`, and an abbreviation is resolved only when exactly one GNU option matches. Parsing stops at `--`.

The tables in `gnuless/tables/` come from `scripts/measure.py`, which does three things:

1. It reads the short and long options of 36 commands from `<cmd> --help` of the GNU coreutils on the measuring machine (9.4, Ubuntu 24.04). The commands: ls cp mv rm mkdir date sort head tail cut tr wc stat touch chmod chown ln readlink realpath du df env timeout mktemp basename dirname tee uniq cat printf seq install split nl od fold.
2. It runs each option against the uutils multicall binary as `coreutils <cmd> <option> --help`, with a dummy value when the option takes one, in an empty temporary directory with a 5 second timeout.
3. It marks an option as rejected only when the exit code is not 0 and the output says unrecognized, unexpected argument, invalid option or not implemented.

Two tables are bundled, both measured on the exact upstream release of the `rust-coreutils` source package that Launchpad lists for each Ubuntu series:

| Table | Ubuntu | Launchpad version | Binary measured |
| --- | --- | --- | --- |
| `uutils-0.10.0.json` | 26.04 | 0.10.0-1ubuntu2~26.04.2 | uutils 0.10.0, `x86_64-unknown-linux-musl` release asset |
| `uutils-0.12.0.json` | 26.10 | 0.12.0-1ubuntu2 | uutils 0.12.0, `x86_64-unknown-linux-musl` release asset |

Result: of 689 GNU options probed per table, 9 are rejected, and the two tables agree. The nine are `df -v`, `install --debug`, `ln -d`, `ln -F`, `ln --directory`, `mv --no-copy`, `split -u`, `split --unbuffered` and `stat --cached`. The sudo-rs rule comes from its README and issue 1299, not from a measurement; the sources are in `gnuless/notes.json`.

The upstream project publishes no checksum file for these assets. Each table records the sha256 of the archive that was downloaded, and says that no upstream checksum exists.

## Measure again

```
mkdir -p /tmp/gnuless-mesure/0.12.0 && cd /tmp/gnuless-mesure/0.12.0
gh release download 0.12.0 -R uutils/coreutils -p 'coreutils-0.12.0-x86_64-unknown-linux-musl.tar.gz'
tar xzf coreutils-0.12.0-x86_64-unknown-linux-musl.tar.gz
cd -
python3 scripts/measure.py \
  --binary /tmp/gnuless-mesure/0.12.0/coreutils-0.12.0-x86_64-unknown-linux-musl/coreutils \
  --archive /tmp/gnuless-mesure/0.12.0/coreutils-0.12.0-x86_64-unknown-linux-musl.tar.gz \
  --version 0.12.0 --ubuntu 26.10 \
  --source-url https://github.com/uutils/coreutils/releases/download/0.12.0/coreutils-0.12.0-x86_64-unknown-linux-musl.tar.gz \
  --out gnuless/tables/uutils-0.12.0.json
```

The measuring script only ever runs the downloaded binary with `--help` or `--version`. To rebuild the images, install Pillow in a separate virtual environment, install gnuless there, and run `python scripts/render_demo.py`; it runs the tool and draws its real output.

## Limits

* The analysis is static. `$CMD -d`, `ln $OPTS a b` and anything built at run time are not resolved.
* A table belongs to one date and one uutils version. A later release may accept more options. Check `gnuless tables` and re-measure when the version in your target Ubuntu changes.
* The probe is approximate. It trusts `--help` to come after the option on the command line, and an option that needs a specific value shape can end up "inconclusive" (12 options in each table, listed under `inconclusive` and never reported).
* GNU options that uutils accepts but implements differently are not detected. For example `date --debug` is accepted by the measured binaries, although [uutils issue 7342](https://github.com/uutils/coreutils/issues/7342) says it is not implemented yet.
* Only the 36 commands listed above are checked, plus `sudo -E` and `sudo --preserve-env` without a list.
* Options that GNU 9.4 does not print in `--help` are unknown to the tool and skipped.
* Commands run through `xargs`, `find -exec`, `sh -c` or `env -S` are not followed, so `xargs ln -d` passes unnoticed.

## License

MIT, see `LICENSE`.
