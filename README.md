# SAGE 应用固件烧录

使用 `px_uploader.py` 烧录板 ID 为 `1010` 的 SAGE 应用固件。飞控须未解锁，烧录端口由上传器独占。自动重启要求飞控应用在该端口能接收 MAVLink 或 NSH 命令。

[烧录命令.txt](烧录命令.txt) 来自桌面 `Sage-Firmware-Upload/烧录命令.txt`，是当前基准。日常流程先让上传器请求重启，遇到无法进入 bootloader 时再用 QGC 手动重启。

NX 地址、串口按实机填写。本页统一用 `apt_sage_default.px4` 举例。烧前生成参数、向 NX 复制和实际烧录都用本次选定的同一份固件。

需要通过上位机烧录的那台 SAGE，请走第一节。Windows 用于传文件和登录 NX，飞控 USB 接在 NX 上，上传器也在 NX 上运行。第二节适用于确认使用新版 UART1 bootloader 且已接到 Windows 串口的 SAGE。两种接法共用烧前保存、生成写入文件和烧后核对流程。

## 烧前保存与准备写入文件

1. 连接这台 SAGE，在 QGroundControl（QGC）的「参数」页使用 **Tools → Refresh** 重新读取。等待下载完成，再用 **Tools → Save to file** 导出 `before-export.params`。使用同一架飞控的完整导出。工具原样保留导出文件，报告比较飞控组件 1。 [QGC 参数操作说明](https://docs.qgroundcontrol.com/master/en/qgc-user-guide/setup_view/parameters.html)
2. 在本目录打开 PowerShell。把下面的 `apt_sage_default.px4` 换成实际要烧录的目标固件，会话目录每次选一个新名称。

   ```powershell
   py -3 .\sage_upgrade.py prepare --before .\before-export.params --firmware .\apt_sage_default.px4 --session .\sessions\sage-01
   ```

   工具会复制烧前导出为 `before.params`，用 [SAGE 参数与固件管理副本](SAGE参数与固件管理/) 的清单和目标固件的参数元数据生成 `to-write/SAGE_defaults.params`，并记录目标固件的 SHA-256。用不同版本的 SAGE 维护清单时，通过 `--manifest` 指定该版本匹配的 `vehicle.json`。
3. 先看会话目录里的 **计划写入差异.md**，确认要写入的值。配套保留了 SAGE 自己的 RC 端点、反向、供电测量系数和 IMU 优先级策略，有单机调整时逐项核对。烧前导出保留当前实机值供比较，写入文件由维护清单生成。


## 一、上位机 NX USB

飞控 USB 接在 NX 上。Windows 负责复制文件和登录 NX。

1. 在 Windows PowerShell 中进入存放 `px_uploader.py` 和固件的目录，复制文件并登录 NX。

   ```powershell
   ssh nvidia@192.168.31.253 "mkdir -p ~/Sage-Firmware-Upload"
   scp .\px_uploader.py .\apt_sage_default.px4 nvidia@192.168.31.253:~/Sage-Firmware-Upload/
   ssh nvidia@192.168.31.253
   ```

2. 在 NX 进入烧录目录。首次使用需要创建虚拟环境并安装 PySerial。如果缺少 `venv`，先执行 `sudo apt install python3-venv`。查找飞控当前的串口。

   ```bash
   cd ~/Sage-Firmware-Upload
   python3 -m venv .venv
   .venv/bin/python -m pip install pyserial
   ls -l /dev/ttyACM* /dev/serial/by-id/* 2>/dev/null
   ```

3. 将 `/dev/ttyACM0` 换成飞控当前的端口，先让上传器请求进入 bootloader 并烧录。

   ```bash
   .venv/bin/python px_uploader.py --port /dev/ttyACM0 ./apt_sage_default.px4
   ```

## 二、Windows UART1

飞控使用新版 UART1 bootloader 时，在烧录目录打开 PowerShell。首次使用安装 PySerial，然后查找 USB-TTL 对应的 COM 口。

```powershell
py -3 -m pip install -r .\requirements.txt
py -3 -m serial.tools.list_ports -v
```

将 `COM16` 换成实际端口。新版 UART1 bootloader 为 `115200`，应用端波特率按实机填写。以应用端 `921600` 为例。

```powershell
py -3 .\px_uploader.py --serial --port COM16 --baud-bootloader 115200 --baud-flightstack 921600 .\apt_sage_default.px4
```

基准另有 `COM15` 示例。应用侧波特率可能为 `921600` 或 `57600` 时，`--baud-flightstack 921600,57600` 会让上传器逐个尝试发送重启请求，UART1 bootloader 仍用 `115200`。

## 三、自动重启失败时

1. 上传器持续等待 bootloader 且还未进入擦除或写入时，按 Ctrl+C 停止。在已经连上飞控的 QGC 中打开 MAVLink 控制台，执行 `reboot -b`。
2. 释放 QGC 占用的烧录端口。NX USB 重启后设备号可能变化，重新查找实际 bootloader 串口。Windows UART1 重新确认 USB-TTL 对应的 COM 口。
3. 用对应接口的 `--no-reboot` 命令。飞控已经在 bootloader 时，可直接从确认端口开始。

   **NX USB**

   ```bash
   ls -l /dev/ttyACM* /dev/serial/by-id/* 2>/dev/null
   .venv/bin/python px_uploader.py --no-reboot --port /dev/ttyACM0 ./apt_sage_default.px4
   ```

   **Windows UART1**

   ```powershell
   py -3 -m serial.tools.list_ports -v
   py -3 .\px_uploader.py --no-reboot --serial --port COM16 --baud-bootloader 115200 .\apt_sage_default.px4
   ```

## 四、确认固件烧录完成

确认输出为 `Found board id: 1010`，并依次完成 `Erase`、`Program`、`Verify` 和 `Rebooting`。

## 五、烧后写入、重启和回读

1. 重新连接同一台飞控。用 QGC MAVLink 控制台的 `ver all` 核对已烧入的固件版本。
2. 等参数完整下载，在 QGC 的「参数」页选 **Tools → Load from file**，选择已审阅的 `sessions/sage-01/to-write/SAGE_defaults.params`。等 QGC 写入并保存后，重启飞控并重新连接。 [QGC 参数操作说明](https://docs.qgroundcontrol.com/master/en/qgc-user-guide/setup_view/parameters.html)
3. 在 QGC 刷新参数，等下载完成，用 **Save to file** 另存为 `after-export.params`，然后在工具目录运行下面的命令。

   ```powershell
   py -3 .\sage_upgrade.py verify --session .\sessions\sage-01 --after .\after-export.params
   ```

4. 打开会话里新建的 `verify-*/回读对比.md`。先看写入文件与实机回读是否一致，再看烧前与烧后完整差异。报告会列出缺项、新增项、类型变化、数值变化和写入范围外的改动。若有写入差异、写入范围外的变化或 Vehicle ID 不一致，核对命令会提示需要审阅。若固件版本确实增删了参数，结合版本记录核对这些变化。

## 六、更换固件

把新的 SAGE 应用 `.px4` 放到烧录目录，替换复制和烧录命令里的示例文件名，并在新会话中从这个 `.px4` 生成对应的写入文件。使用 NX 时，重新复制对应的固件文件。bootloader `.bin` 按自己的交付说明处理。

## 参数管理副本

[SAGE参数与固件管理/](SAGE参数与固件管理/) 是 [FlightConfig 的 SAGE 快照](https://github.com/channgan/flight-config/tree/main/snapshots/cy-sage-1.17) 的副本，保留生成器、清单和板级配置的原目录结构。上游维护入口仍在 [FlightConfig](https://github.com/channgan/flight-config)。每次换用新的维护配套时，使用目标固件对应的快照或清单。实机导出和核对报告存放在本地 `sessions/`。

## 基准校验

在 PowerShell 查看当前基准的 SHA-256。

```powershell
Get-FileHash -LiteralPath '.\烧录命令.txt' -Algorithm SHA256
```

预期值为 `5676141ccbcbf5b0b9287c5d6373aa8bcf8f8d9c68660471b2e98db788bcb397`。`px_uploader.py` 保留桌面 SAGE 烧录包中的源码及 PX4 许可证。2026-10-20 的原件可在[历史记录](历史记录/说明更新前_20261020/烧录命令.txt)查看。
