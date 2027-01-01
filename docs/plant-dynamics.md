# Bioreactor model dynamics

The virtual plant represents an aerobic moving-bed biofilm reactor. Microorganisms attached to moving carriers oxidize ammonia. Aeration transfers oxygen into the liquid. The model assumes a well-mixed reactor with constant liquid volume, negligible oxygen in the incoming feed, and a single lumped nitrification process. Nitrification lowers ammonia concentration. This model does not track oxidized nitrogen species or the removal of total nitrogen.

## States and signals

| Symbol | Meaning | Unit | Available from the plant |
|---|---|---|---|
| $S_N$ | Bulk and effluent ammonia concentration | mg N/L | Sensor |
| $S_O$ | Bulk dissolved oxygen | mg O₂/L | Sensor |
| $X_b$ | Active attached biomass per carrier surface area | mg biomass/m² | Hidden |
| $L_b$ | Effective film thickness | mm | Hidden |
| $u_a$ | Normalized aeration command | 0–1 | Controller input to plant |
| $Q$ | Influent and effluent flow | L/h | Experiment input |
| $S_{N,in}$ | Influent ammonia concentration | mg N/L | Experiment input |

Simulation time and the commanded inputs complete the experiment record. The plant exposes no numerical model parameter set.

## Balances

Ammonia enters with the feed and leaves with the effluent. Biological oxidation is an additional sink. The rate $r_N$ is measured per unit liquid volume.

$$
\dot S_N = \frac{Q}{V}(S_{N,in}-S_N)-r_N
$$

Aeration drives oxygen transfer. The rate decreases as dissolved oxygen approaches saturation. Flow carries oxygen out, and nitrification consumes oxygen at rate $\alpha r_N$.

$$
\dot S_O = (k_{La,0}+k_{La,1}u_a)(S_{O,\mathrm{sat}}-S_O)
 - \frac{Q}{V}S_O-\alpha r_N
$$

Active biomass grows when both substrates are available. It decreases through decay and thickness-dependent detachment. Biofilm thickness increases with new biomass production and decreases through erosion.

$$
\dot X_b = \mu_{\mathrm{eff}}X_b-k_dX_b-k_{\mathrm{det},X} L_bX_b
$$

$$
\dot L_b = k_g\mu_{\mathrm{eff}}X_b-k_{\mathrm{det},L}L_b
$$

The growth model uses saturating ammonia and oxygen terms. A thicker film reduces effective activity through the factor $\eta$.

$$
\eta(L_b) = \frac{1}{1+\beta_\eta L_b^2},\qquad
\mu_{\mathrm{eff}}
 = \eta(L_b)\mu_{\max}\frac{S_N}{K_N+S_N}\frac{S_O}{K_O+S_O},\qquad
r_N = \frac{a_b}{Y_N}\mu_{\mathrm{eff}}X_b
$$

Here $V$ is liquid volume, $a_b$ is active carrier area per liquid volume, and $Y_N$ is biomass yield per ammonia nitrogen oxidized. The other coefficients describe oxygen transfer and demand, substrate limitation, growth, and film losses. Biomass and thickness have distinct balances. They can temporarily move in opposite directions because the growth and loss terms balance differently.

## Dynamics to investigate

- **Fast oxygen response.** Aeration directly changes the oxygen-transfer rate. A step in feed affects ammonia first, then oxygen demand.
- **Slow biofilm response.** Active biomass and thickness change slowly. Experiments with the same current feed can give different sensor traces if their previous operating histories differ.
- **Capacity limits.** Once the blower is at full command, the actual dissolved oxygen can stay below its target. If available oxygen limits ammonia oxidation, effluent ammonia rises.
- **Hidden states.** Both sensors depend on the shared biological production rate. Similar sensor histories can arise from different biomass, thickness, or kinetic coefficients. Treat estimates of hidden states as hypotheses supported by your experiments.

The model is illustrative and uncalibrated. Report agreement with the executable separately from claims about a physical reactor. Sensor lag, measurement noise, pH, temperature changes, and spatial gradients are outside this exercise's plant model.
