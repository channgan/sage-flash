# SAGE 应用固件烧录

使用 `px_uploader.py` 烧录板 ID 为 `1010` 的 SAGE 应用固件。准备对应交付包里的 `.px4` 文件。下文沿用原件中的示例文件名 `receiver_state_sync_legacy.px4`。

[烧录命令.txt](烧录命令.txt) 是桌面 `历史记录/说明更新前_20261020/烧录命令.txt` 的逐字节副本，也是唯一烧录命令基准。本页按接口展开原件的步骤。NX 地址、串口和固件文件名按实机与交付包替换。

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

1. 在 Windows PowerShell 中进入存放 `px_uploader.py` 和固件的目录，复制文件并登录 NX。

   ```powershell
   ssh nvidia@192.168.31.253 "mkdir -p ~/Sage-Firmware-Upload"
   scp .\px_uploader.py .\receiver_state_sync_legacy.px4 nvidia@192.168.31.253:~/Sage-Firmware-Upload/
   ssh nvidia@192.168.31.253
   ```

2. 确认飞控 USB 已接到 NX，在 NX 进入烧录目录。首次使用，在运行上传器的 Python 3 环境中安装 PySerial。然后查看 USB 串口。

   ```bash
   cd ~/Sage-Firmware-Upload
   python3 -m pip install pyserial
   ls -l /dev/ttyACM* /dev/serial/by-id/* 2>/dev/null
   ```

3. 已确认飞控 bootloader 对应的设备时，直接进入第 4 步。还未看到设备时，先在 NX 监测新串口。

   ```bash
   udevadm monitor --udev --subsystem-match=tty --property
   ```

   保持监测运行，在 Windows QGC 的 MAVLink 控制台执行 `reboot -b`。记下 NX 输出中的 `DEVNAME=/dev/ttyACM…`，按 Ctrl+C 结束监测，再执行第 2 步的串口查询。出现多个设备时，用下面的命令核对厂商、型号和序列号，并替换为实际候选端口。

   ```bash
   udevadm info -q property -n /dev/ttyACM0 | grep -E '^(ID_VENDOR|ID_MODEL|ID_SERIAL)='
   ```

   仍未出现 `ttyACM` 时，执行 `lsusb` 和 `sudo dmesg | tail -n 40` 检查设备，然后停止本次烧录。

4. 将 `/dev/ttyACM0` 换成已确认的端口，在 NX 执行。这里的 `--no-reboot` 让上传器等待已经进入 bootloader 的飞控。

   ```bash
   python3 px_uploader.py --no-reboot --port /dev/ttyACM0 ./receiver_state_sync_legacy.px4
   ```

## 二、Windows UART1

飞控使用新版 UART1 bootloader 时，在烧录目录打开 PowerShell。首次使用，在 Python 3 环境中安装依赖，并查询实际 COM 口。

```powershell
py -3 -m pip install -r .\requirements.txt
py -3 -m serial.tools.list_ports -v
```

关闭占用该端口的程序，确认飞控未解锁，将 `COM16` 换成实际端口。原件的 UART1 bootloader 波特率为 `115200`，应用端波特率为 `921600`。

```powershell
py -3 .\px_uploader.py --serial --port COM16 --baud-bootloader 115200 --baud-flightstack 921600 .\receiver_state_sync_legacy.px4
```

## 三、确认固件烧录完成

确认输出为 `Found board id: 1010`，并依次完成 `Erase`、`Program`、`Verify` 和 `Rebooting`。

## 四、烧后写入、重启和回读

1. 重新连接同一台飞控。用 QGC MAVLink 控制台的 `ver all` 核对已烧入的固件版本。
2. 等参数完整下载，在 QGC 的「参数」页选 **Tools → Load from file**，选择已审阅的 `sessions/sage-01/to-write/SAGE_defaults.params`。等 QGC 写入并保存后，重启飞控并重新连接。 [QGC 参数操作说明](https://docs.qgroundcontrol.com/master/en/qgc-user-guide/setup_view/parameters.html)
3. 在 QGC 刷新参数，等下载完成，用 **Save to file** 另存为 `after-export.params`，然后在工具目录运行下面的命令。

   ```powershell
   py -3 .\sage_upgrade.py verify --session .\sessions\sage-01 --after .\after-export.params
   ```

4. 打开会话里新建的 `verify-*/回读对比.md`。先看写入文件与实机回读是否一致，再看烧前与烧后完整差异。报告会列出缺项、新增项、类型变化、数值变化和写入范围外的改动。若有写入差异、写入范围外的变化或 Vehicle ID 不一致，核对命令会提示需要审阅。若固件版本确实增删了参数，结合版本记录核对这些变化。

## 五、更换固件

把新的 SAGE 应用 `.px4` 放到烧录目录，替换复制和烧录命令里的示例文件名，并在新会话中从这个 `.px4` 生成对应的写入文件。使用 NX 时，重新复制对应的固件文件。bootloader `.bin` 按自己的交付说明处理。

## 参数管理副本

[SAGE参数与固件管理/](SAGE参数与固件管理/) 是 [FlightConfig 的 SAGE 快照](../FlightConfig/snapshots/cy-sage-1.17/) 的副本，保留生成器、清单和板级配置的原目录结构。上游维护入口仍在 [FlightConfig](../FlightConfig/)。每次换用新的维护配套时，使用目标固件对应的快照或清单。实机导出和核对报告存放在本地 `sessions/`。

## 基准校验

在 PowerShell 查看固定原件的 SHA-256。

```powershell
Get-FileHash -LiteralPath '.\烧录命令.txt' -Algorithm SHA256
```

预期值为 `9320003461c04d93a8376888bf375a3136124e23addc4fb0d5eeec9c1356844c`。`px_uploader.py` 保留桌面 SAGE 烧录包中的源码及 PX4 许可证。
