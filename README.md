# P2000T M2009 Wi-Fi Cartridge Hardware

[![Bekkie firmware release](https://img.shields.io/github/v/release/Bekkie/P2000T-M2009-cartridge?label=Bekkie%20firmware&color=2E7D32)](https://github.com/Bekkie/P2000T-M2009-cartridge/releases/latest)
[![PCB design in KiCad 10](https://img.shields.io/badge/PCB-KiCad%2010-314CB0)](pcb/)
[![3D-printable enclosure](https://img.shields.io/badge/Enclosure-3D%20print-B24B15)](enclosure/README.md)

> [!IMPORTANT]
> This repository is limited to the **PCB and 3D-printable enclosure designs**.
> The **central project archive** for the M2009 cartridge, including firmware, releases, and setup documentation, is [Bekkie/P2000T-M2009-cartridge](https://github.com/Bekkie/P2000T-M2009-cartridge).

The cartridge uses a Raspberry Pi Pico W to emulate the Miniware M2009 modem on the Philips P2000T.

<p align="center">
  <a href="docs/images/m2009-assembled.jpg"><img src="docs/images/m2009-assembled.jpg" width="348" alt="Assembled M2009 cartridge with red and green LEDs at the label end"></a>
  <a href="docs/images/m2009-exploded.jpg"><img src="docs/images/m2009-exploded.jpg" width="371" alt="Exploded view of the M2009 cartridge with bent-lead LEDs on the PCB between the enclosure halves"></a>
</p>

## Firmware and setup

- Download `m2009-emulator.uf2` from [Bekkie’s latest release](https://github.com/Bekkie/P2000T-M2009-cartridge/releases/latest).
- Follow the [M2009 modem emulator guide](https://github.com/Bekkie/P2000T-M2009-cartridge/blob/main/docs/m2009-modem-emulator.md) for Wi-Fi configuration and operation.

## PCB

Open the [KiCad project](pcb/p2000t-m2009-cartridge.kicad_pro) in KiCad 10. The [schematic](pcb/p2000t-m2009-cartridge.kicad_sch), [board layout](pcb/p2000t-m2009-cartridge.kicad_pcb), and [project libraries and models](pcb/components/) are in `pcb/`. Generate Gerber and drill files from the board layout you intend to fabricate.

## Enclosure

The canonical build uses the [bent-LED enclosure](enclosure/bent-leds/), with both LEDs at the label end. The [front-facing LED enclosure](enclosure/) is an alternate build. The [enclosure guide](enclosure/README.md) lists the STL parts, printing instructions, and assembly hardware. The printable STLs were generated from the OpenSCAD case project at [ifilot/p2000t-cartridges-openscad](https://github.com/ifilot/p2000t-cartridges-openscad).

### Micro-USB opening

The 12.5 × 8.5 mm side opening is centred on the Pico W’s micro-USB receptacle. The receptacle face sits 10.7 mm behind the outer side wall in CAD.

<p align="center">
  <a href="docs/images/m2009-usb-port-clearance.png"><img src="docs/images/m2009-usb-port-clearance.png" width="420" alt="Close-up of the Pico W micro-USB receptacle through the bent-LED cartridge’s side opening"></a>
</p>
