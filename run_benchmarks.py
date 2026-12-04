import time, array, math, gc
from machine import Pin
import rp2
import shrike

BITSTREAM_FILE = "FPGA_bitstream_MCU.bin"

print("Flashing FPGA bitstream...")
shrike.flash(BITSTREAM_FILE)
try:
    shrike.SPI.deinit()
except Exception:
    pass
time.sleep_ms(100)

spi_cs   = Pin(1, Pin.OUT, value=1)
spi_sck  = Pin(2, Pin.OUT, value=0)
spi_mosi = Pin(3, Pin.OUT, value=0)
q_state  = Pin(14, Pin.OUT, value=0)
p_active = Pin(0, Pin.IN, None)
p_msb    = Pin(15, Pin.IN, None)

OP_WAIT = 0b00 << 14
OP_PLAY = 0b01 << 14
OP_LOOP = 0b10 << 14
OP_COND = 0b11 << 14

CMD_RESET = 0xE000
CMD_START = 0xF000

def send_word(word):
    spi_cs.value(0)
    for bit in range(15, -1, -1):
        spi_mosi.value((word >> bit) & 1)
        spi_sck.value(1)
        spi_sck.value(0)
    spi_cs.value(1)

def prime_start_command():
    spi_cs.value(0)
    for bit in range(15, 0, -1):
        spi_mosi.value((CMD_START >> bit) & 1)
        spi_sck.value(1)
        spi_sck.value(0)
    spi_mosi.value(CMD_START & 1)

def fire_start_edge():
    spi_sck.value(1)
    spi_sck.value(0)
    spi_cs.value(1)

def load_program(instructions):
    send_word(CMD_RESET)
    for instr in instructions:
        send_word(instr & 0xFFFF)

# Reusable 25 MHz (40 ns/sample, 80 us window) PIO Logic Analyzer
FREQ = 25_000_000
DT_NS = 1_000_000_000 // FREQ
N_WORDS = 1000
BUF = array.array("I", [0] * N_WORDS)

@rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_LEFT, autopush=True, push_thresh=32)
def pio_capture():
    wrap_target()
    in_(pins, 16)
    wrap()

sm = rp2.StateMachine(0, pio_capture, freq=FREQ, in_base=Pin(0))

def capture_once(qubit_measured_1=False, return_trace=False):
    q_state.value(1 if qubit_measured_1 else 0)
    prime_start_command()

    sm.active(0)
    sm.restart()
    while sm.rx_fifo():
        sm.get()

    dma = rp2.DMA()
    ctrl = dma.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=0x04)
    dma.config(read=0x50200020, write=BUF, count=N_WORDS, ctrl=ctrl, trigger=True)

    sm.active(1)
    fire_start_edge()
    while dma.active():
        pass
    sm.active(0)
    dma.close()

    pulses = []
    in_p = False
    start_idx = 0
    idx = 0
    for w in BUF:
        for s in ((w >> 16) & 0xFFFF, w & 0xFFFF):
            val = s & 1
            if val == 1 and not in_p:
                in_p = True
                start_idx = idx
            elif val == 0 and in_p:
                in_p = False
                pulses.append((start_idx, idx - start_idx))
            idx += 1

    if not return_trace:
        return pulses

    if pulses:
        i0 = max(0, pulses[0][0] - 10)
        i1 = min(N_WORDS * 2, pulses[-1][0] + pulses[-1][1] + 15)
    else:
        i0, i1 = 0, 100

    act_chars = []
    msb_chars = []
    for k in range(i0, i1):
        w = BUF[k >> 1]
        s = (w >> 16) if (k & 1) == 0 else (w & 0xFFFF)
        act_chars.append("1" if (s & 1) else "0")
        msb_chars.append("1" if ((s >> 15) & 1) else "0")

    return pulses, "".join(act_chars), "".join(msb_chars)

def stats(vals):
    n = len(vals)
    mean = sum(vals) / n
    var = sum((x - mean) ** 2 for x in vals) / n
    return mean, math.sqrt(var), min(vals), max(vals)

# TEST 1: Single-Shot Ramsey + Active Reset Traces (|0> vs |1>)
ramsey_seq = [
    OP_PLAY,           # PC 0: First pi/2 Gaussian pulse (320 ns)
    OP_WAIT | 50,      # PC 1: Ramsey free-evolution delay (1000 ns)
    OP_PLAY,           # PC 2: Second pi/2 Gaussian pulse (320 ns)
    OP_WAIT | 25,      # PC 3: Readout window (500 ns)
    OP_COND,           # PC 4: Active Reset (fire pi pulse ONLY if qubit_state == 1)
    OP_WAIT | 0        # PC 5: HALT
]
load_program(ramsey_seq)

p0, act0, msb0 = capture_once(qubit_measured_1=False, return_trace=True)
p1, act1, msb1 = capture_once(qubit_measured_1=True,  return_trace=True)
print(f"\n[TEST 1] Ramsey |0> pulses: {len(p0)} | Ramsey |1> (Active Reset) pulses: {len(p1)}")

# TEST 2: 100-Shot Jitter & Active-Reset Reliability Benchmark
N_SHOTS = 100
ramsey_gaps = []
reset_gaps = []
w1_list = []
w3_list = []
valid_shots = 0

print(f"\n[TEST 2] Running {N_SHOTS}-shot Active Reset jitter benchmark...")
for _ in range(N_SHOTS):
    p = capture_once(qubit_measured_1=True, return_trace=False)
    if len(p) == 3:
        valid_shots += 1
        ramsey_gaps.append((p[1][0] - p[0][0]) * DT_NS)
        reset_gaps.append((p[2][0] - p[1][0]) * DT_NS)
        w1_list.append(p[0][1] * DT_NS)
        w3_list.append(p[2][1] * DT_NS)

m_ram, s_ram, mn_ram, mx_ram = stats(ramsey_gaps)
m_rst, s_rst, mn_rst, mx_rst = stats(reset_gaps)
m_w1,  s_w1,  mn_w1,  mx_w1  = stats(w1_list)

print(f"  Valid 3-pulse shots : {valid_shots}/{N_SHOTS} ({100.0*valid_shots/N_SHOTS:.1f}%)")
print(f"  Ramsey P1->P2 (ns)  : mean={m_ram:.1f}, std={s_ram:.1f}, min={mn_ram}, max={mx_ram} (theory: 1360 ns)")
print(f"  Reset  P2->P3 (ns)  : mean={m_rst:.1f}, std={s_rst:.1f}, min={mn_rst}, max={mx_rst} (theory: 860 ns)")
print(f"  Pulse 1 width (ns)  : mean={m_w1:.1f}, std={s_w1:.1f}, min={mn_w1}, max={mx_w1} (theory: 320 ns)")

# TEST 3: OP_LOOP Hardware Loop (5-Pulse CPMG Echo Train)
cpmg_seq = [
    OP_PLAY,                    # PC 0: Gaussian echo pulse (320 ns)
    OP_WAIT | 25,               # PC 1: Inter-pulse wait (500 ns)
    OP_LOOP | (4 << 4) | 0,     # PC 2: Jump to PC 0 four times -> 5 pulses total
    OP_WAIT | 0                 # PC 3: HALT
]
load_program(cpmg_seq)
p_cpmg, act_cpmg, msb_cpmg = capture_once(qubit_measured_1=False, return_trace=True)
cpmg_gaps = [(p_cpmg[i+1][0] - p_cpmg[i][0]) * DT_NS for i in range(len(p_cpmg) - 1)]
print(f"\n[TEST 3] CPMG OP_LOOP pulses detected: {len(p_cpmg)} (expected 5)")
print(f"  Inter-pulse periods (ns): {cpmg_gaps} (theory: ~880 ns)")

# SAVE ALL DATA TO benchmark_data.txt ON BOARD
gc.collect()
with open("benchmark_data.txt", "w") as f:
    f.write(f"DT_NS={DT_NS}\n")
    f.write(f"VALID_SHOTS={valid_shots}/{N_SHOTS}\n")
    f.write("ACT0=" + act0 + "\n")
    f.write("MSB0=" + msb0 + "\n")
    f.write("ACT1=" + act1 + "\n")
    f.write("MSB1=" + msb1 + "\n")
    f.write("ACT_CPMG=" + act_cpmg + "\n")
    f.write("MSB_CPMG=" + msb_cpmg + "\n")
    f.write("SHOTS_RAMSEY=" + ",".join(map(str, ramsey_gaps)) + "\n")
    f.write("SHOTS_RESET=" + ",".join(map(str, reset_gaps)) + "\n")
    f.write("SHOTS_W1=" + ",".join(map(str, w1_list)) + "\n")
    f.write("SHOTS_W3=" + ",".join(map(str, w3_list)) + "\n")

print("\nSaved all waveforms & 100-shot stats to benchmark_data.txt on RP2040.")