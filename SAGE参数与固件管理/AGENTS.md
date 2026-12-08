# SAGE 参数维护快照

此目录为cy-sage-1.17的维护工具与配置交付副本，不是完整固件源码。当前快照对应b235ee611e构建。固件源码仍在apx的cy-sage-1.17维护，不在此编译或混入3mode实现。
23002当前UART7 SBUS、UART8 MAVLink57600；23001独立保留，23003已退役。参数从相应vehicle.json生成，不单独手改交付值。完整配套排除单机测量校准，保留既有72项RC端点及IMU优先级策略。

## SAGE 23002 日志初始参数新基准（2026-12-08）

- 用户明确确认log_171_2026-12-7-19-12-44.ulg的initial参数快照作为23002新基准。回传1009项，906项完整维护中35项更新、871项保持；103项单机校准/身份/状态及既有排除项不补入公共配套。不将initial冒充日志末尾参数或新固件实飞验证。
- 采用8S/8000mAh、单节空电3.0V；更新姿态/速度控制、50/100Hz低通、外部视觉航向融合、位置模式Direct velocity、三个IMU槽位优先级、RC7/9/11端点及Offboard通道8、日志组合145。SDLOG_PROFILE只改变日志话题，不能据此声称启用避障；保持双向DShot/EDT开启和仅FFT动态陷波。
- 13项原有机架默认同步清单生成：BAT1_N_CELLS、BAT1_V_EMPTY、IMU_DGYRO_CUTOFF、IMU_GYRO_CUTOFF、MC_PITCHRATE_D/I/K、MC_ROLLRATE_D/I/K、MC_YAWRATE_I、MC_YAW_P、SDLOG_PROFILE。其余22项仍在外部完整配套，传感器测量偏移/比例不写入。全部set-default，旧保存值优先，UART1/QGC、UART6/DDS、SBUS和数传保持；23001独立保留。
- 更新默认需构建新主固件。要完整迁移需导入本版906项并保存重启回读；若实机已经等于此快照，先核对，不机械重导。RC端点与IMU槽位优先级按既有SAGE例外写入，需核对设备槽位；硬件/安装未变且校准有效不需因本次重校准。
