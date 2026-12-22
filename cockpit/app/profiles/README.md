# Device profiles

One small file per family of devices read over SNMP: UPS, NAS, printers. Adding a model means adding a file here, no code.
*Un petit fichier par famille d'équipements lus en SNMP : onduleurs, NAS, imprimantes. Ajouter un modèle, c'est ajouter un fichier ici, sans code.*

```yaml
name: Synology                       # brand or standard
kind: nas                            # ups, nas or printer
test: .1.3.6.1.4.1.6574.1.1.0        # an OID that only these devices answer
values:                              # single values, shown on the device sheet
  - key: temperature                 # battery, runtime, load, temperature, power, system... (see gear.py, LABELS)
    oid: .1.3.6.1.4.1.6574.1.2.0
    unit: "°C"                       # %, °C, min, s, V, W
    scale: 1                         # raw value × scale
    warn_above: 60                   # warn_above, bad_above, warn_below, bad_below
  - key: system
    oid: .1.3.6.1.4.1.6574.1.1.0
    states: { 1: ok, 2: bad }        # number: ok, warn, bad or info; [level, text] to say more
tables:                              # lines: disks, volumes, toners
  - key: volumes
    name: .1.3.6.1.4.1.6574.3.1.1.2  # column with the name
    state: .1.3.6.1.4.1.6574.3.1.1.3
    states: { 1: ok, 11: [bad, degraded] }
    free: .1.3.6.1.4.1.6574.3.1.1.4  # free or used, and total: a percentage used
    total: .1.3.6.1.4.1.6574.3.1.1.5
    warn_above: 85
```

Try it with your device (`snmpwalk -v2c -c <community> <address> .1.3.6.1.4.1`), then open a pull request with the file and the answers it gave, addresses and names removed. Only reads, never `snmpset`.
