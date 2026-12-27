#!/usr/bin/env python3
"""Local read-only Mach-O report; no target execution, patching, or uploading."""
import argparse
import pathlib
import subprocess

def observe(command,max_chars=40000):
    # Cap output before displaying; external binary data is never interpreted as commands.
    try:
        r=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                         timeout=15,check=False)
    except subprocess.TimeoutExpired:
        return "[Inspection timed out]"
    t=r.stdout[:max_chars].decode("utf-8","replace")
    return ("[Exit %d]\n" % r.returncode if r.returncode else "")+t+("\n[Output limited]" if len(r.stdout)>max_chars else "")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("file",help="One local Mach-O executable or library you own or are authorized to analyze.")
    p.add_argument("--authorized",action="store_true",required=True,help="Confirm authorization for the selected file.")
    p.add_argument("--disassembly",action="store_true",help="Include bounded static instruction disassembly.")
    args=p.parse_args()
    binary=pathlib.Path(args.file).expanduser().resolve(strict=True)
    if not binary.is_file() or binary.stat().st_size>100*1024*1024:
        p.error("Select a regular local binary smaller than 100 MiB.")
    path=str(binary)
    kind=observe(["/usr/bin/file","-b",path],512)
    if "Mach-O" not in kind:
        p.error("This helper only supports Mach-O binaries; launch Ghidra for other permitted files.")
    print("Local inspection only; target was not executed.\n\nTYPE\n"+kind)
    print("\nHEADER\n"+observe(["/usr/bin/otool","-hv",path],8000))
    print("\nLINKED LIBRARIES\n"+observe(["/usr/bin/otool","-L",path],10000))
    print("\nSYMBOLS (bounded)\n"+observe(["/usr/bin/nm","-nm",path],20000))
    if args.disassembly:
        print("\nDISASSEMBLY (bounded)\n"+observe(["/usr/bin/otool","-tvV",path],40000))

if __name__=="__main__":
    main()
