# SAGE 23002：UART7 SBUS、UART8 MAVLink 57600

## 2026-12-14 遥控解锁与急停

23002 保留 CH7 急停，取消 CH10 解锁。已有旧配置时先将 `RC_MAP_ARM_SW` 设为 0，确认写入后再设 `MAN_ARM_GESTURE=1`。若映射仍存在，飞控会自动关闭手势。手势保持时间仍为 1 秒。23001 保留原解锁方式和急停通道。

两套维护参数都设 `COM_KILL_DISARM=0`。现有镜像默认仍为 5 秒，需写入参数并保存。飞控处理急停并上锁后，拨回开关不能自动恢复动力，空中误触同样会失去动力。拆桨重启并回读，核实旧通道无效、正常手势可用、急停后保持上锁及重新上电不解锁。没有新增开机摇杆回中检查。

## SAGE 23002 接线默认更新（2026-12-02，取代此前23002接线说明）

- 用户最终确认23002固化UART7 PF6 SBUS（RC_SBUS_PRT_CFG=300、CRSF/RCInput端口=0），UART8 PE0/PE1 MAVLink Normal 57600（MAV_1_CONFIG=103、MODE/RATE/FLOW_CTRL/FORWARD=0、RADIO_CTL=1、SER_TEL3_BAUD=57600）。不是关闭MAVLink；23001与23003保持原配置，23003仍115200。
- 23002仍由config/sbus_uart8/vehicle.json维护，目录名及工具--profile uart8仅为兼容历史标识，不再表示当前接收机接UART8。完整900→906项：SBUS103→300、MAV_1_CONFIG0→103，新添6项数传设置，其余898项保持。采用历史烧后回读加用户明确接线变更，新版实机回读待核验。
- rc.sage_sbus由23002机架加载；新增rc.sage_tel8_23002在公共通信默认之后、rc.serial之前仅23002加载，均set-default。空参数机架仍0；已保存值优先，不清FRAM、不自动切机架、不刷bootloader。UART1/QGC与UART6/DDS921600及本地UTC同步保持。
- 旧23002若已保存新端口和数传57600，只刷主固件后核对；仍为旧值则导入本版完整配套或定向修改上述参数，保存重启。完整导入会写72项RC端点与IMU槽位优先级，单机测量校准排除；硬件/安装未变且校准有效时不必重校准。23001/23003不导此配套。3mode仅同步本规则，不移植实现。

以下为首次建立23002的历史记录，不作为当前接线指引。

# SAGE 原型机 SBUS / UART8，23002

2026-11-24 根据用户 `原型机sbus.params` 建立独立机型。原 23001/CRSF 清单和默认脚本保持不变，两机型共用 apt_sage_default 主固件及 Board ID 1010。不是更换 bootloader。

## 来源与迁移

原回传为 fefbe084bf 固件的主飞控1021项。现有901项维护范围中，900项在本次回传出现；移出已经关闭且未报告的 RC_CRSF_TEL_EN。回传其余121项属于单机校准/身份/运行状态或既有审查排除项，不机械追加。保留72项RC端点例外，按本次SBUS回传更新；导入会写入这些端点，不能承诺保留另行校准的遥控行程。

完整维护900项，其中898项与回传相同，只有两项主动迁移：

| 参数 | 回传 | 本配套 |
| --- | --- | --- |
| SYS_AUTOSTART | 23001 | 23002 |
| RC_SBUS_PRT_CFG | 300（UART7） | 103（TELEM3 / UART8） |

TELEM3是串口配置系统的逻辑标签：此板对应 /dev/ttyS6、UART8 RX PE0/TX PE1，SBUS只接RX并共地。不是UART3；原EXT2/UART3雷达授时、TELEM1/UART1及TELEM2/UART6不变。独立sbus_rc设置100000/8E2和反相，SER_TEL3_BAUD通用默认不控制SBUS速率，不补进900项。用户已通过手工启动确认UART8能解码18通道、约100Hz；新固件持久启动、断联失控及飞行效果尚待实机验证。

## 分层与生成

vehicle.json为唯一数值源，Tools/sage_sbus_profile.py复用sage_params.py的校准排除、元数据校验、序列化和回读比较。

- 共享板级4项与通信32项沿用23001；新工具拒绝通过23002改写这些公共策略。
- 23002独立机架生成81项几何/控制/滤波等默认，与本回传一致。
- 接收机接线放独立 rc.sage_sbus：RC_CRSF_PRT_CFG=0、RC_PORT_CONFIG=0、RC_SBUS_PRT_CFG=103，由23002脚本加载，再经rc.serial启动驱动。
- 其余业务参数、通道映射及72项端点在完整外部配套；均按回传保留。COM_RC_IN_MODE=5不改。
- 所有新增启动命令为set-default，不清FRAM、不自动选机架、不触发重置。旧保存值仍优先，仅刷固件或仅改机架号不能代替完整参数迁移。

在仓库根目录：

```sh
python3 Tools/sage_sbus_profile.py check --metadata build/apt_sage_default/parameters.xml
python3 Tools/sage_sbus_profile.py audit-readback --metadata build/apt_sage_default/parameters.xml --readback /path/to/readback.params
python3 Tools/sage_sbus_profile.py export --metadata build/apt_sage_default/apt_sage_default.px4 --readback /path/to/readback.params --output /path/to/output
```

write命令仅更新23002机架与rc.sage_sbus，不写23001/共享板级脚本。审计允许清单记录的上述两项迁移，任何其他回读值变化或缺项需先复审，不能静默导出。

## 烧录后

备份实机→刷入含23002和UART8映射的主固件→导入此组合完整900项→保存→重启回读。应看到 SYS_AUTOSTART=23002、RC_SBUS_PRT_CFG=103、另外两接收驱动端口0；sbus_rc status设备为/dev/ttyS6且found。

核对通道：横滚1、俯仰2、油门3、偏航4，模式6、急停7、当时解锁10（已取消）；按实际拨杆测试方向、行程、油门最低与失控保护。传感器硬件/安装未变且校准有效则保留，不因换SBUS一律重校准IMU。原回传完整备份不提交源码。

## SAGE 23002 双向DShot与EDT参数（2026-12-02）

- 1202-1705.params回读1007项，原906项维护值全部一致；随后用户明确要求加入双向DShot和EDT。23002完整配套将DSHOT_BIDIR_EN、DSHOT_BIDIR_EDT由0改1，其余904项保持，数量仍906。PWM_MAIN_TIM0=-4继续DShot300，IMU_GYRO_DNF_EN=2继续仅FFT，不擅自开启ESC RPM陷波。
- 本次只更新hardware_profiles.current外部配套，不改固件默认、启动脚本、模板或构建。沿用b235ee611e固件（回读身份为facf2974e2），均已包含相应驱动。用户需将两个开关设为启用，保存重启后回读；无需仅为本次重刷或重校准。真实RPM/EDT字段仍需实机确认，参数启用不等于电调已返回扩展数据。23001、UART1/QGC、UART6/DDS和数传配置保持。

## SAGE 23002 日志初始参数新基准（2026-12-08）

- 用户明确确认log_171_2026-12-7-19-12-44.ulg的initial参数快照作为23002新基准。回传1009项，906项完整维护中35项更新、871项保持；103项单机校准/身份/状态及既有排除项不补入公共配套。不将initial冒充日志末尾参数或新固件实飞验证。
- 采用8S/8000mAh、单节空电3.0V；更新姿态/速度控制、50/100Hz低通、外部视觉航向融合、位置模式Direct velocity、三个IMU槽位优先级、RC7/9/11端点及Offboard通道8、日志组合145。SDLOG_PROFILE只改变日志话题，不能据此声称启用避障；保持双向DShot/EDT开启和仅FFT动态陷波。
- 13项原有机架默认同步清单生成：BAT1_N_CELLS、BAT1_V_EMPTY、IMU_DGYRO_CUTOFF、IMU_GYRO_CUTOFF、MC_PITCHRATE_D/I/K、MC_ROLLRATE_D/I/K、MC_YAWRATE_I、MC_YAW_P、SDLOG_PROFILE。其余22项仍在外部完整配套，传感器测量偏移/比例不写入。全部set-default，旧保存值优先，UART1/QGC、UART6/DDS、SBUS和数传保持；23001独立保留。
- 更新默认需构建新主固件。要完整迁移需导入本版906项并保存重启回读；若实机已经等于此快照，先核对，不机械重导。RC端点与IMU槽位优先级按既有SAGE例外写入，需核对设备槽位；硬件/安装未变且校准有效不需因本次重校准。

## SAGE 23002 保留加速度位置模式（2026-12-08）

- 用户烧后回读sbus原型机1208回读.params（22f8272482）共1010项，明确保留MPC_POS_MODE=4（Acceleration based）。维护值由0改4，其余905项不变，完整906项全部与该回读一致。该确认取代此前initial快照的Direct velocity选择。
- 只更新完整外部参数，实际固件默认已经为4；启动脚本、模板、固件和连接不变，沿用22f8272482，不重编译。当前实机已为4，无需为此次重导、重刷或重校准。LND_FLIGHT_T_HI/LO等单机状态仍不纳入公共配套；COM_EXT_ODOM_ACT仍按固件已有默认，未新增到完整文件。

## SAGE 23002 水平速度2 m/s（2026-12-08）

- 用户明确水平最高速度统一2 m/s、垂直不改。完整906项中仅MPC_VEL_MANUAL 10→2、MPC_XY_CRUISE 5→2、MPC_XY_VEL_MAX 12→2，其余903项保持；MPC_POS_MODE=4，升降上限3/1.5保持。侧飞/后退-1继承遥控水平速度，慢速位置模式受相同上限约束；MPC_XY_VEL_ALL保持负值，不新增自动覆盖联动。
- 本次作为外部速度配套更新，不改原81项机架默认、公共参数定义或启动脚本，沿用22f8272482主固件，无需重新烧录或校准。三项裸固件默认仍10/5/12，须导入新版参数或定向设置并保存重启回读；不能声称仅刷固件就有2 m/s。
- 目标元数据给MPC_VEL_MANUAL/MPC_XY_CRUISE标注min=3，但控制器会将二者约束到MPC_XY_VEL_MAX=2，且原生MPC_XY_VEL_ALL可写低于3的值。清单记录两个精确值2的有据例外，不放宽通用校验；QGC单项编辑如受元数据限制使用NSH设置。此为速度控制设定限制，不承诺风扰、瞬态或绕过速度控制的姿态/加速度指令下实际速度绝不超过2。

## SAGE 硬同步总开关（2026-12-10）

用户最终确认全部关闭。新增SAGE_SYNC_EN，Disabled(0)默认关闭GPRMC、雷达PPS和相机触发；Enabled(1)恢复原本地UTC同步。保存重启生效，DDS校时及UART1/QGC、UART6/DDS不变。底层不再提前创建同步任务，rc.board_sensors在参数加载后检查开关启动；手工启动入口也检查开关。旧机首次刷此固件新参数默认0，不需重校准。23002原906项保持，完整配套新增本项为907项；23001配套不改，使用新固件同样继承关闭默认。需台架验证实际波形；软件测试不代表实机验证。
