# Deterministic Quantum Pulse Sequencer & Conditional Active Reset on a Sub-$5 FPGA

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24845357.svg)](https://doi.org/10.5281/zenodo.24845357)
A minimal, hardware-verified **16-bit quantum control pulse sequencer** with **sub-microsecond conditional active reset** implemented on the **Vicharak Shrike-lite** (RP2040 + Renesas SLG47910V ForgeFPGA).

Inspired by open-source superconducting qubit controllers such as **QICK (Quantum Instrumentation Control Kit)**, this prototype demonstrates deterministic nanosecond-scale pulse sequencing, hardware looping (CPMG echo trains), and real-time feed-forward branching (`|0⟩` vs. `|1⟩` active reset) using only **15.54% of a 1,120-LUT FPGA**, verified with zero external test equipment via a **25 MHz RP2040 PIO+DMA internal logic analyzer**.

---

## Key Hardware Results (v1.0)

| Metric | Theoretical (50.0 MHz) | Measured (Shrike-lite Hardware) | Notes |
| :--- | :--- | :--- | :--- |
| **100-Shot Reliability** | 100% | **100 / 100 (100.0%)** | Zero missed pulses or cycle slips |
| **Gaussian Pulse Width (`OP_PLAY`)** | 320 ns (16 cycles) | **320 ns** (280–320 ns) | ±1 PIO sample (40 ns) quantization |
| **Ramsey Interval (`P1 → P2`)** | 1360 ns (68 cycles) | **1334.8 ± 19.3 ns** `[1320, 1360]` | Total spread = 40 ns (1 PIO LSB) |
| **Active Reset Interval (`P2 → P3`)** | 860 ns (43 cycles) | **834.4 ± 13.9 ns** `[800, 840]` | Conditional π-pulse fires strictly on `\|1⟩` |
| **Hardware Loop (`OP_LOOP` CPMG)** | 5 pulses (~880 ns period) | **5 / 5 pulses** (`840–880 ns`) | Zero software overhead during execution |
| **FPGA Utilization** | — | **174 / 1,120 LUT5s (15.54%)** | 72 FFs, 40 CLBs, 0 BRAMs |

---

## 1. System Architecture

The design partitions control and real-time execution across the two silicon dies on the Shrike-lite:

* **Host & Analyzer (RP2040):** Flashes the SLG47910V bitstream over SPI0, uploads 16-bit pulse programs into FPGA instruction memory, drives the simulated qubit readout discriminator line (`qubit_state`), and captures FPGA outputs in real time using a DMA-backed PIO state machine sampling at **25 MHz (40 ns resolution)**.
* **Deterministic Sequencer Core (SLG47910V FPGA @ 50 MHz):**
  * **Clock Domain Crossing (CDC):** Dual-flip-flop synchronizers on `spi_sck`, `spi_mosi`, `spi_cs_n`, and `qubit_state` prevent metastability across the asynchronous RP2040-to-FPGA interface.
  * **SPI Loader & IMEM:** Shifts 16-bit instruction words into a 16-word register-based instruction memory (`imem[0:15]`).
  * **4-Bit Gaussian Envelope LUT:** 16-sample amplitude lookup table (`320 ns` pulse duration at 50 MHz), with the MSB (`pulse_dac_msb`) active during the central 8 cycles (`160 ns` peak).
  * **4-State Control FSM:** Executes `S_IDLE`, `S_FETCH`, `S_WAIT`, and `S_PLAY` with single-cycle deterministic transitions.

---

## 2. 16-Bit Instruction Set Architecture (ISA)

| Instruction / Command | Encoding `[15:14]` \| `[13:0]` | Operation |
| :--- | :--- | :--- |
| `OP_WAIT` | `00` \| `cycles[13:0]` | Stall for `cycles` clock ticks (20 ns each). `cycles == 0` executes `HALT` (`S_IDLE`). |
| `OP_PLAY` | `01` \| `unused` | Output one 16-sample (320 ns) Gaussian envelope on `pulse_active` / `dac_out[3:0]`. |
| `OP_LOOP` | `10` \| `count[13:4], target[3:0]` | Deterministic hardware loop: branch to PC `target` for `count` iterations. |
| `OP_COND` | `11` \| `unused` | Conditional active reset: fire a 320 ns π-pulse if `qubit_state == 1`, else skip. |
| `CMD_RESET` | `0xE000` (SPI control) | Reset IMEM write pointer and hold FSM in `S_IDLE`. |
| `CMD_START` | `0xF000` (SPI control) | Trigger deterministic execution starting at `PC = 0`. |

---

## 3. Verified Shrike-Lite Pinout & Toolchain Notes

> **Important Shrike-lite Bring-Up Note:** On the Vicharak Shrike-lite, the internal RP2040-to-FPGA traces (`F3`–`F6`, `F17`–`F18`) correspond to the SLG47910V's **GPIO numbers (`GPIO03`–`GPIO06`, `GPIO17`–`GPIO18`)**, *not* the QFN package `[PIN X]` numbers shown in brackets in ForgeFPGA Workshop's I/O Planner. In Go Configure Software Hub (GCSH), output pads must be configured as **`1x push pull`** with **`Resistor: Hi-Z`**, and MicroPython must call `shrike.SPI.deinit()` after `shrike.flash()` to release `GPIO0`.

| Verilog Port (`main.v`) | Direction | RP2040 GPIO | Shrike-lite Bus | ForgeFPGA I/O Planner Function |
| :--- | :--- | :--- | :--- | :--- |
| `clk` | Input | Internal | 50 MHz OSC | `OSC_CLK` |
| `osc_en` | Output | Internal | OSC Enable | `OSC_EN` |
| `spi_sck` | Input | `GPIO2` | `F3` (`SPI_CLK`) | `GPIO03_IN [PIN 16]` |
| `spi_cs_n` | Input | `GPIO1` | `F4` (`SPI_SS`) | `GPIO04_IN [PIN 17]` |
| `spi_mosi` | Input | `GPIO3` | `F5` (`SPI_SI`) | `GPIO05_IN [PIN 18]` |
| `pulse_active` / `_oe` | Output | `GPIO0` | `F6` (`SPI_SO`) | `GPIO06_OUT` / `GPIO06_OE [PIN 19]` |
| `pulse_dac_msb` / `_oe` | Output | `GPIO15` | `F17` | `GPIO17_OUT` / `GPIO17_OE [PIN 8]` |
| `qubit_state` | Input | `GPIO14` | `F18` | `GPIO18_IN [PIN 9]` |

---

## 4. Hardware Verification & Benchmarks

### 4.1 Ramsey Interferometry + Conditional Active Reset (`|0⟩` vs. `|1⟩`)
Program loaded: `OP_PLAY` (320 ns) → `OP_WAIT 50` (1000 ns) → `OP_PLAY` (320 ns) → `OP_WAIT 25` (500 ns) → `OP_COND` → `HALT`.

* **Run A (`qubit_state = 0`):** Only the two Ramsey π/2 pulses fire; the active-reset branch is suppressed.
* **Run B (`qubit_state = 1`):** The FPGA detects the excited-state flag in hardware and fires the conditional π-pulse immediately after the readout window.

![Ramsey and Conditional Active Reset Waveforms](figures/fig1_ramsey_active_reset.png)

### 4.2 Hardware Looping: 5-Pulse CPMG Echo Train (`OP_LOOP`)
Program loaded: `OP_PLAY` → `OP_WAIT 25` → `OP_LOOP (count=4, target=0)` → `HALT`. All five 320 ns Gaussian pulses execute autonomously in hardware with centered `pulse_dac_msb` peaks.

![5-Pulse CPMG Echo Train](figures/fig2_cpmg_loop.png)

### 4.3 100-Shot Timing Stability & RC Oscillator Characterization
Across 100 consecutive active-reset trials, **100/100 shots** produced the exact 3-pulse sequence with a total min-to-max spread of **40 ns** on every measured interval—matching the 1-LSB quantization floor of the asynchronous 25 MHz RP2040 PIO capture clock.

![100-Shot Timing Stability Benchmark](figures/fig3_jitter_benchmark.png)

* **Oscillator Frequency Offset:** Both intervals measure ~2–3% faster than ideal 50.0 MHz (`1334.8 ns` vs. `1360 ns` for 68 cycles $\Rightarrow f_{\text{osc}} \approx 50.95\text{ MHz}$). This is within the SLG47910V's ±5% internal RC oscillator tolerance and motivates adding an external quartz crystal / PLL clock reference in the v2.0 companion PCB.

---

## 5. FPGA Resource Utilization

Synthesized in **Renesas ForgeFPGA Workshop** (0 errors; bitstream `FPGA_bitstream_MCU.bin`, 46,408 bytes, CRC32 `0xD2913439`):

* **CLB LUT5s:** 174 / 1,120 (15.54%)
* **Flip-Flops:** 72 total (66 CLB FFs [5.89%], 6 IOB FFs [0.82%])
* **CLBs:** 40 / 140 (28.57%)
* **GPIOs / OSC / BRAMs:** 6 / 19 GPIOs (31.58%), 1 / 1 OSC (100%), 0 / 8 4k BRAMs

---

## 6. Reproducing the Results

1. Upload `fpga/FPGA_bitstream_MCU.bin` to the root (`/`) of the Shrike-lite RP2040 using Thonny.
2. Run `firmware/run_benchmarks.py` on the RP2040 to flash the FPGA, execute the Ramsey, 100-shot jitter, and CPMG tests, and generate `benchmark_data.txt`.
3. Download `benchmark_data.txt` to your PC and run:
   ```bash
   python analysis/plot_benchmarks.py
