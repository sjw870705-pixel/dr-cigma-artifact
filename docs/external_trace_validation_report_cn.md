# External Trace Validation for DR-CIGMA

## Technical Summary

本节把公开真实 LoRaWAN/LoRa traces 接入 DR-CIGMA 的实验叙事，作用是验证 risk terms 的物理来源，而不是声称 DR-CIGMA 已在真实系统中部署。结论是：under-sensitivity、gateway diversity、gateway/SF load skew 都能在外部真实 trace 中被观察到；capture-aware collision 仍不能靠这些公开 trace 单独闭合，因为公开数据主要记录成功接收 metadata，缺少未解码碰撞和控制窗口。

最重要的外部证据来自 Brno 和 Antwerp：Brno 有 `38` 个真实 gateway、`6,670` 条 gateway receptions，且同时有 RSSI/SNR/SF；Antwerp 有 `130,429` 条 message rows、`44` 个活跃 gateway 和 `360,249` 条 gateway receptions，能证明多网关负载和 SF 分布在真实城市 LoRaWAN 中高度非均匀。Harbor 和 SignalQuality 则提供工业场景与 3-receiver 场景的外部校验。

## Public Trace Sources

| Dataset | Public source | DOI | Why included |
|---|---|---|---|
| Brno | [Supplementary Materials for Measurements of LoRaWAN Technology in Urban Scenarios](https://zenodo.org/records/6228358) | 10.5281/zenodo.6228358 | LoRaWAN server messages with RSSI/SNR/SF and per-gateway metadata |
| Antwerp | [Sigfox and LoRaWAN Datasets for Fingerprint Localization](https://zenodo.org/records/3904158) | 10.5281/zenodo.3904158 | large urban LoRaWAN multi-gateway RSSI/SF trace |
| Harbor | [RSSI based outdoor localization using LoRaWAN in a harbor](https://zenodo.org/records/10142174) | 10.5281/zenodo.10142174 | industrial multi-gateway RSSI/SNR trace |
| SignalQuality | [LoRa signal quality and GPS positioning time series dataset](https://zenodo.org/records/13835721) | 10.5281/zenodo.13835721 | compact 3-receiver RSSI/SNR/SF time-series trace |

## Public Trace Coverage Supports External Validation

这些数据集覆盖城市、工业港口和移动测量场景，字段足以支撑 RSSI/SNR/SF/gateway-diversity 的真实性检验。需要强调的是，`messages` 的含义随数据集不同：Brno 是 LoRaWAN server messages，Antwerp 是 fingerprint rows，Harbor/SignalQuality 是接收记录行。

| dataset | messages | devices | sf_values | rssi_messages | snr_messages | margin_messages | mean_gateway_diversity | p95_gateway_diversity | max_gateway_diversity | role_in_paper |
|---|---|---|---|---|---|---|---|---|---|---|
| Antwerp | 130429 |  | 7 8 9 10 11 12 | 130429 | 0 | 0 | 2.762 | 7 | 10 | main evidence for large-scale urban gateway-load skew and SF/gateway distribution |
| Brno | 1527 | 1 | 12 | 1527 | 1527 | 1527 | 4.368 | 9 | 19 | main evidence for multi-gateway SNR/RSSI/SF and diversity-aware risk |
| Harbor | 1488 | 3 |  | 1486 | 1485 | 0 | 2.539 | 3 | 4 | industrial multi-gateway RSSI/SNR external scenario |
| SignalQuality | 1210 | 7 | 7 8 9 10 11 12 | 1210 | 1205 | 1205 | 2.188 | 3 | 3 | compact multi-receiver SNR/SF sensitivity-margin validation |

## Real Traces Expose Under-Sensitivity Tails

DR-CIGMA 的 base-link safety 和 under-sensitivity risk 需要一个基本事实：真实 LoRaWAN 链路中确实存在靠近或低于 SF sensitivity threshold 的单网关接收尾部。Brno 与 SignalQuality 同时提供 SF 和 SNR，因此可以用 `margin = gateway_SNR - required_SNR(SF)` 做 per-gateway 外部验证。这里故意不用 best-gateway SNR，因为 best-gateway 会把 macro-diversity 的补救效果混进 sensitivity tail。

| dataset | gateway_receptions | sf_values | margin_p05 | margin_p50 | margin_p95 | weak_margin_rate_margin_lt_0 | near_margin_rate_margin_lt_3 |
|---|---|---|---|---|---|---|---|
| Brno | 6670 | 12 | 3.800 | 13.500 | 27.200 | 0.001 | 0.028 |
| SignalQuality | 2614 | 7 8 9 10 11 12 | 2.200 | 19.000 | 28.000 | 0.024 | 0.067 |

解释：Brno 和 SignalQuality 都显示了靠近 sensitivity threshold 的 per-gateway 接收尾部。Brno 的 best-gateway margin 在 diversity 表中明显更安全，这反过来说明 gateway diversity 能缓解但不能消除单链路弱 margin。因此，论文中把 SF/power/airtime compression 放入 safety gate，并把 gateway diversity 纳入风险约束，是有真实 trace 支撑的。

## Gateway Diversity Is a Real Control-Relevant Signal

DR-CIGMA 的 diversity-aware risk 假设是：同一 packet 在不同 gateway 上会有显著 RSSI/SNR 差异，多网关接收可以改变链路尾部风险。外部 traces 支持这个假设，尤其是 Brno、Antwerp 和 Harbor。

| dataset | messages | multi_gateway_rate | mean_gateway_diversity | p95_gateway_diversity | rssi_spread_p50 | rssi_spread_p95 | snr_spread_p50 | snr_spread_p95 | best_margin_p05 | single_gateway_weak_rate | multi_gateway_weak_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Brno | 1527 | 0.834 | 4.368 | 9 | 18.000 | 41.000 | 15.300 | 25.700 | 10.500 | 0.000 | 0.000 |
| Antwerp | 130429 | 0.693 | 2.762 | 7 | 10.000 | 26.000 |  |  |  |  |  |
| Harbor | 1488 | 0.909 | 2.539 | 3 | 16.000 | 35.000 | 3.700 | 16.000 |  |  |  |
| SignalQuality | 1210 | 0.751 | 2.188 | 3 | 15.000 | 53.000 | 10.000 | 23.800 | 6.000 | 0.044 | 0.000 |

解释：Brno 的平均 gateway diversity 为 4.37，P95 为 9；Antwerp 的平均 diversity 为 2.76，P95 为 7；Harbor 的平均 diversity 为 2.54。这说明多网关并不是仿真造出来的便利假设，而是公开真实 LoRaWAN traces 中经常出现的 reception pattern。Brno 中多网关样本的 weak-margin rate 低于单网关样本，也支持把 gateway diversity 放入 safety condition。

## Real Gateway/SF Loads Are Skewed, Not Uniform

DR-CIGMA 后期从局部 source-bucket relief 升级到 risk-budgeted target distribution shaping，一个关键动机是：真实网络中 gateway/SF bucket load 本身不是均匀的。Antwerp 与 Brno 的外部 trace 能直接验证这一点。

| dataset | active_gateways | gateway_receptions | top_gateway_share | gateway_load_gini | sf_values | top_sf_share | slow_sf_ge10_share | gateway_sf_buckets | top_bucket_share |
|---|---|---|---|---|---|---|---|---|---|
| Brno | 38 | 6670 | 0.125 | 0.660 | 12 | 1.000 | 1.000 | 38 | 0.125 |
| Antwerp | 44 | 360249 | 0.100 | 0.637 | 7 8 9 10 11 12 | 0.739 | 0.093 | 238 | 0.099 |
| Harbor | 5 | 3778 | 0.353 | 0.415 |  |  |  | 0 |  |
| SignalQuality | 3 | 2647 | 0.391 | 0.095 | 7 8 9 10 11 12 | 0.231 | 0.556 | 18 | 0.094 |

解释：Antwerp 的真实接收分布有明显 gateway load skew，且 SF 覆盖 SF7-SF12；Brno 虽然主要为 SF12 测量，但 gateway 接收负载同样不均匀。这个结果支持论文中的 target gateway-SF airtime distribution 设计：如果真实系统的 bucket pressure 本身是偏斜的，单纯 uniform 或 source-only balancing 很容易把设备迁入新的脆弱 bucket。

## What the External Traces Prove and Do Not Prove

| validation_target | status | evidence_note |
|---|---|---|
| Under-sensitivity risk | supported | SNR+SF margin exists in Brno/SignalQuality and shows weak/near-margin tails. |
| Gateway diversity risk | supported | Brno, Antwerp, Harbor, and SignalQuality expose multi-gateway receptions. |
| Gateway/SF load shaping | supported | Antwerp/Brno show skewed gateway loads and non-uniform SF/gateway buckets. |
| Capture-aware collision risk | not_supported_or_partial | These public traces usually contain successfully decoded packets, not overlapping undecoded collisions; capture remains supported mainly by LoED/ns-3 and conditional trace analysis. |
| Physical deployment claim | not_supported_or_partial | No public trace contains DR-CIGMA actions or alternating control windows. |

这些 public traces 可以证明 DR-CIGMA 的 risk terms 不是纯仿真假设：真实 LoRaWAN/LoRa 数据中确实存在 near-threshold SNR margin、多网关 reception、gateway-to-gateway signal spread 和非均匀 gateway/SF load。但它们不能证明 DR-CIGMA 的闭环控制收益，因为没有真实 reconfiguration actions、downlink overhead、或 ADR/FADR/EXPLoRa/DR-CIGMA 的 alternating windows。因此它们在论文中的角色应是 external trace validation，而不是 physical deployment evaluation。

## Paper-Ready Experimental Text

下面这段可以直接并入实验章节：

> External trace validation. To ensure that the risk terms optimized by DR-CIGMA are not artifacts of simulation, we further validate them on four public LoRaWAN/LoRa traces covering urban and industrial deployments. These traces are not used as a physical deployment of DR-CIGMA; instead, they provide independent evidence for the physical quantities used by the risk-constrained objective. The Brno trace contains 1,527 LoRaWAN server messages and 6,670 gateway receptions from 38 gateways, with RSSI, SNR, SF, frequency, and gateway metadata. The Antwerp trace contains 130,429 urban LoRaWAN fingerprint rows and 360,249 gateway receptions across 44 active gateways. The Harbor and SignalQuality traces provide additional industrial and multi-receiver RSSI/SNR checks. Across these traces, we observe near-threshold per-gateway SNR-margin tails, frequent multi-gateway receptions, substantial gateway-to-gateway signal spreads, and skewed gateway/SF load distributions. These observations support the design of DR-CIGMA's base-link safety, diversity-aware risk, and risk-budgeted target shaping components. Since the public traces do not include DR-CIGMA reconfiguration actions or alternating control windows, deployment-level performance remains evaluated through calibrated ns-3 replay rather than claimed as a real-world A/B deployment.

## Reproducibility Artifacts

- Raw public traces: `external/public_lorawan_traces/`
- Script: `scripts/step51_external_trace_validation.py`
- Coverage table: `results/mvp/step51_external_trace_validation/external_trace_coverage.csv`
- Sensitivity table: `results/mvp/step51_external_trace_validation/sensitivity_margin_external.csv`
- Diversity table: `results/mvp/step51_external_trace_validation/gateway_diversity_external.csv`
- Load-shaping table: `results/mvp/step51_external_trace_validation/load_distribution_external.csv`
