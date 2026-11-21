# SAGE 应用固件烧录

使用 `px_uploader.py` 烧录板 ID 为 `1010` 的 SAGE 应用固件。准备对应交付包里的 `.px4` 文件。下文沿用原件中的示例文件名 `receiver_state_sync_legacy.px4`。

[烧录命令.txt](烧录命令.txt) 是桌面 `历史记录/说明更新前_20261020/烧录命令.txt` 的逐字节副本，也是唯一烧录命令基准。本页按接口展开原件的步骤。NX 地址、串口和固件文件名按实机与交付包替换。

需要通过上位机烧录的那台 SAGE，请走第一节。Windows 用于传文件和登录 NX，飞控 USB 接在 NX 上，上传器也在 NX 上运行。第二节适用于确认使用新版 UART1 bootloader 且已接到 Windows 串口的 SAGE。

## 一、NX USB（通过上位机烧录）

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

## 三、完成标志

确认输出为 `Found board id: 1010`，并依次完成 `Erase`、`Program`、`Verify` 和 `Rebooting`。

## 四、更换固件

把新的 SAGE 应用 `.px4` 放到烧录目录，替换复制和烧录命令里的示例文件名。使用 NX 时，重新复制对应的固件文件。bootloader `.bin` 和参数文件按各自的版本交付说明处理。

## 基准校验

在 PowerShell 查看固定原件的 SHA-256。

```powershell
Get-FileHash -LiteralPath '.\烧录命令.txt' -Algorithm SHA256
```

预期值为 `9320003461c04d93a8376888bf375a3136124e23addc4fb0d5eeec9c1356844c`。`px_uploader.py` 保留桌面 SAGE 烧录包中的源码及 PX4 许可证。
