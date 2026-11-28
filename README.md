# Kali Linux Virtual Terminal

A terminal simulator written in Python that imitates a Kali Linux session: a
virtual file system, a shell and a catalogue of security tools. It runs
offline, needs only the standard library and never touches the real system:
every command works on in-memory state.

## Requirements

Python 3.8 or newer. No packages to install.

## Run

```sh
python3 Kali-Linux-Virtual-Terminal
```

On Windows, `python Kali-Linux-Virtual-Terminal` or `py -3`.

## Commands

Type `help` for the command list, `tools` for the security tools and `exit` to
leave. `HELP` in this repository holds the same reference as plain text.

## Tests

```sh
python -m unittest discover -s tests -v
```

The suite launches the simulator in a subprocess and checks that it starts,
answers `help` and `tools`, ignores unknown commands and exits cleanly.

## Notes

- It is educational: commands print plausible output instead of running
  anything.
- Output uses box-drawing characters; on a console that cannot render them they
  are replaced instead of crashing the program.
