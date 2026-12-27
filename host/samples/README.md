# 回放示例

`replay_demo.csv` 由上位机模拟器按真实记录列生成：

`time, tick_ms, mv_r37, mv_r38, freq_r39, freq_r40, keys, leds, alarm, period_ms`

前 24 个采样点使用较低报警阈值，因此会出现报警；之后阈值调高，报警解除。采样周期为 200 ms。

在上位机里点“打开 CSV”，选择本文件，再点“播放”。不需要开发板。
