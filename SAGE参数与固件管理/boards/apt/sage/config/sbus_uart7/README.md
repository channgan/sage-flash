# SAGE 23003：UART7 SBUS / UART8 MAVLink 数传

2026-12-02 用户按接线图要求另建机型：接收机使用 UART7 RX PF6，UART8 RX PE0 / TX PE1 用于数传。保留 23001 CRSF 与 23002 UART8 SBUS 的独立清单和启动行为。

用户确认 UART8 使用 MAVLink、115200。实际交付镜像、构建提交及验证记录以桌面独立“原型机SBUS_UART7固件与参数”版本目录为准；实机接收、数传和飞行验证尚待完成。

## 来源与分层

维护源为本目录 vehicle.json，基于用户的《原型机sbus烧后回读.params》（6812cf3aa6，1003 项）。完整维护 906 项：原 900 项中 897 项保持一致，SYS_AUTOSTART 从 23002 改为 23003、RC_SBUS_PRT_CFG 从 103 改为 300、MAV_1_CONFIG 从 0 改为 103；另补 6 项启用数传所需配置，均经目标元数据及消费者审查。

- UART7 对应 RC=300、/dev/ttyS5，独立 sbus_rc 启动后自行设置 SBUS 波特率与帧格式。
- rc.sage_sbus7 设置三个默认：RC_SBUS_PRT_CFG=300、RC_CRSF_PRT_CFG=0、RC_PORT_CONFIG=0；由 23003 机架加载。已保存参数优先。
- UART8 对应 TELEM3=103、/dev/ttyS6。实例1使用 MAV_1_CONFIG=103、MODE=0（Normal）、RATE=0（按串口速率自动分配，115200 对应约5760 B/s）、FLOW_CTRL=0（TX/RX接线无需RTS/CTS）、FORWARD=0、RADIO_CTL=1、SER_TEL3_BAUD=115200。MAV_1_HL_FREQ 只用于高延迟模式，不加入。
- 专用 rc.sage_tel8 由 rc.board_mavlink 在公共默认之后、rc.serial 启动之前仅对23003加载。否则公共 MAV_1_CONFIG=0 会覆盖较早的机架默认；所有设置仍用 set-default，已保存值优先。
- 81 项机架默认与公共板级基准保持；公共通信仅新增23003条件入口，其他机架行为不变。UART1 QGC 与 UART6 DDS 仍为 921600；UART3/EXT2 雷达授时仍为 9600。
- 72 项 RC 端点例外和传感器优先级策略沿用本次回读；导入完整维护参数会写入这些值。单机传感器设备 ID、测量校准等继续排除。

## 生成与审计

Tools/sage_sbus_profile.py 增加 `--profile uart7` 选择本机型；不传时仍维护原 23002。支持 write、check、validate、audit-readback、export，必须指定实际目标的 --metadata，审计和导出还需 --readback。

启动脚本使用 set-default，不清 FRAM，不通过参数版本或 SYS_AUTOCONFIG 触发重置。发布后首次迁移需刷入含 23003 的主固件，再导入对应完整参数、保存、重启回读；旧固件不认识新机架。不得把源码检查或既往 UART8 接收成功视为 UART7 实机验证。
