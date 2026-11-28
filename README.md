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

The file commands operate on a real in-memory tree, so state persists until you
exit:

```sh
mkdir -p /root/demo
cd /root/demo
echo "hola mundo" > saludo.txt   # > crea, >> añade
cat saludo.txt
cp saludo.txt copia.txt
mv copia.txt otro.txt
grep hola /root/demo
find /root -name '*.txt'
chmod 600 otro.txt
ls -l
rm otro.txt
```

`cd` validates the target, `rm` needs `-r` for directories, and `grep`/`find`
walk the virtual tree instead of printing canned output. `su` updates `HOME`,
`USER` and the working directory. Security tools still print plausible
simulated output: nothing is executed against the network or the host.

## Tests

```sh
python -m unittest discover -s tests -v
```

The suite covers the file system round-trip (`mkdir`, `cd`, redirects, `cat`,
`cp`, `mv`, `chmod`, `grep`, `find`, `rm`), user switching, `ps aux`/`sudo -l`
routing and a full session in a subprocess.

## Notes

- It is educational: security commands print plausible output instead of
  running anything.
- Output uses box-drawing characters; on a console that cannot render them they
  are replaced instead of crashing the program.
- The file system is reset on every launch.
