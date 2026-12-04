import numpy as np
import matplotlib.pyplot as plt

# 1. Parse benchmark_data.txt
data = {}
with open("benchmark_data.txt", "r") as f:
    for line in f:
        if "=" in line:
            k, v = line.strip().split("=", 1)
            data[k] = v

dt_ns = int(data["DT_NS"])
dt_us = dt_ns / 1000.0

def to_arr(bitstr):
    return np.array([int(c) for c in bitstr], dtype=float)

def time_axis(arr):
    first_high = int(np.argmax(arr > 0)) if np.any(arr > 0) else 0
    return (np.arange(len(arr)) - first_high) * dt_us

plt.rcParams.update({
    "font.size": 10,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "figure.dpi": 300
})

# =============================================================================
# FIGURE 1: Ramsey Sequence + Conditional Active Reset (|0> vs |1>)
# =============================================================================
act0, msb0 = to_arr(data["ACT0"]), to_arr(data["MSB0"])
act1, msb1 = to_arr(data["ACT1"]), to_arr(data["MSB1"])
t0, t1 = time_axis(act0), time_axis(act1)

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 5.6), sharex=True)
fig.suptitle("Shrike-Lite FPGA Quantum Pulse Sequencer: Ramsey + Conditional Active Reset", fontweight="bold")

# Panel A: |0> state
ax1.step(t0, act0, where="post", color="#1f77b4", lw=1.8, label="pulse_active (GPIO0)")
ax1.step(t0, msb0 * 0.75, where="post", color="#ff7f0e", lw=1.4, ls="--", label="pulse_dac_msb / Gaussian Peak (GPIO15)")
ax1.fill_between(t0, 0, act0, step="post", color="#1f77b4", alpha=0.12)
ax1.set_title("Run A: Qubit Measured in |0⟩ (qubit_state = 0) → Active Reset Suppressed (2 Pulses)", loc="left", fontsize=10)
ax1.set_ylabel("Logic Level")
ax1.set_ylim(-0.15, 1.45)
ax1.set_yticks([0, 1])
ax1.legend(loc="upper center", ncol=2, fontsize=8.5, framealpha=0.95)

# Panel B: |1> state
ax2.step(t1, act1, where="post", color="#2ca02c", lw=1.8, label="pulse_active (GPIO0)")
ax2.step(t1, msb1 * 0.75, where="post", color="#d62728", lw=1.4, ls="--", label="pulse_dac_msb / Gaussian Peak (GPIO15)")
ax2.fill_between(t1, 0, act1, step="post", color="#2ca02c", alpha=0.12)
ax2.set_title("Run B: Qubit Measured in |1⟩ (qubit_state = 1) → Conditional π-Pulse Fired (3 Pulses)", loc="left", fontsize=10)
ax2.set_xlabel("Time Relative to First Pulse Edge (µs)")
ax2.set_ylabel("Logic Level")
ax2.set_ylim(-0.15, 1.62)
ax2.set_yticks([0, 1])
ax2.legend(loc="upper center", ncol=2, fontsize=8.5, framealpha=0.95)

# Annotate pulses cleanly below the top legend bar
ax2.annotate("π/2 #1\n(320 ns)", xy=(0.16, 1.05), ha="center", fontsize=8)
ax2.annotate("π/2 #2\n(320 ns)", xy=(1.52, 1.05), ha="center", fontsize=8)
ax2.annotate("Active Reset π\n(OP_COND)", xy=(2.32, 1.05), ha="center", fontsize=8, color="#b22222", fontweight="bold")

plt.tight_layout()
plt.savefig("fig1_ramsey_active_reset.png", bbox_inches="tight")
plt.close()

# =============================================================================
# FIGURE 2: Hardware OP_LOOP (5-Pulse CPMG Echo Train)
# =============================================================================
act_c, msb_c = to_arr(data["ACT_CPMG"]), to_arr(data["MSB_CPMG"])
tc = time_axis(act_c)

fig, ax = plt.subplots(figsize=(9, 3.2))
ax.step(tc, act_c, where="post", color="#6a3d9a", lw=1.8, label="pulse_active (GPIO0)")
ax.step(tc, msb_c * 0.75, where="post", color="#ff7f0e", lw=1.4, ls="--", label="pulse_dac_msb / Gaussian Peak (GPIO15)")
ax.fill_between(tc, 0, act_c, step="post", color="#6a3d9a", alpha=0.12)
ax.set_title("Hardware OP_LOOP Execution: 5-Pulse CPMG Echo Train (50 MHz Core, 40 ns PIO Capture)", fontweight="bold")
ax.set_xlabel("Time Relative to First Pulse Edge (µs)")
ax.set_ylabel("Logic Level")
ax.set_ylim(-0.15, 1.35)
ax.set_yticks([0, 1])
ax.legend(loc="upper right", fontsize=8.5)

plt.tight_layout()
plt.savefig("fig2_cpmg_loop.png", bbox_inches="tight")
plt.close()

# =============================================================================
# FIGURE 3: 100-Shot Timing Jitter & Feedback Latency Distribution
# =============================================================================
ramsey_shots = np.array([int(x) for x in data["SHOTS_RAMSEY"].split(",")])
reset_shots  = np.array([int(x) for x in data["SHOTS_RESET"].split(",")])

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 4.0))
fig.suptitle(f"100-Shot Timing Stability Benchmark ({data['VALID_SHOTS']} Valid Shots | 40 ns PIO Quantization)", fontweight="bold")

for ax, vals, theory, title, color in [
    (ax1, ramsey_shots, 1360, "Ramsey Interval (Pulse 1 → Pulse 2)", "#1f77b4"),
    (ax2, reset_shots,   860, "Readout-to-Reset Interval (Pulse 2 → Pulse 3)", "#2ca02c"),
]:
    # Bin edges shifted by +/-20 ns around multiples of 40 ns so bars center directly on measured values
    bins = np.arange(vals.min() - 60, vals.max() + 101, 40)
    ax.hist(vals, bins=bins, color=color, alpha=0.75, edgecolor="black", rwidth=0.75)
    ax.axvline(theory, color="#d62728", ls="--", lw=1.6, label=f"Theory: {theory} ns")
    ax.axvspan(theory - 40, theory + 40, color="#d62728", alpha=0.1, label="±40 ns PIO LSB")
    ax.set_title(title, fontsize=10)
    ax.set_xlabel("Measured Interval (ns)")
    ax.set_ylabel("Shot Count")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.28)
    ax.text(
        0.04, 0.94,
        f"Mean: {vals.mean():.1f} ns\nStd Dev: {vals.std():.1f} ns\nRange: [{vals.min()}, {vals.max()}] ns",
        transform=ax.transAxes, va="top", fontsize=8.5,
        bbox=dict(boxstyle="round", facecolor="white", alpha=0.9)
    )
    ax.legend(loc="upper right", fontsize=8, framealpha=0.95)

plt.tight_layout()
plt.savefig("fig3_jitter_benchmark.png", bbox_inches="tight")
plt.close()

print("Updated all 3 figures cleanly.")