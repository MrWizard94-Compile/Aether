import pathlib,sys
left,right=map(pathlib.Path,sys.argv[1:3])
bad=[p for p in sys.argv[3:] if (left/p).read_bytes()!=(right/p).read_bytes()]
print(bad)
raise SystemExit(bool(bad))
