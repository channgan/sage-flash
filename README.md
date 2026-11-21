# SAGE 上位机烧录工具

使用现有 PX4 串口上传器，经 NX 的 USB 虚拟串口或 Windows 的 UART1 烧录匹配的 SAGE 应用固件。

## 固定操作基准

[烧录命令.txt](烧录命令.txt) 来自桌面烧录包的 `历史记录/说明更新前_20261020/烧录命令.txt`，按原字节保存，是本目录唯一的烧录命令基准。新版本号、固件文件名、实机端口和配套说明写入各自的版本交付记录。实际执行时，按原文提示替换示例值。

| 接口 | 原文规定的流程 |
| --- | --- |
| NX USB | 先确认飞控 bootloader 对应的 USB 串口，再用原文第 6 步的 `--no-reboot` 命令。需要手动进入 bootloader 时按原文第 4 步操作。 |
| Windows UART1 | 实机使用新版 UART1 bootloader 时，采用原文末尾的 Windows 命令。示例端口为 `COM16`，bootloader 为 `115200`，应用端为 `921600`。 |

原文 SHA-256 为 `9320003461c04d93a8376888bf375a3136124e23addc4fb0d5eeec9c1356844c`。在 PowerShell 中可用下列命令检查副本。

```powershell
Get-FileHash -LiteralPath '.\烧录命令.txt' -Algorithm SHA256
```

## 使用

1. 在实际运行上传器的一侧安装 Python 3 和 PySerial。Windows 用 `py -3 -m pip install -r requirements.txt`，NX 用 `python3 -m pip install -r requirements.txt`。使用虚拟环境时，用虚拟环境里的 Python 安装并运行上传器。
2. 从对应版本的固件交付包拿到匹配的 SAGE 应用 `.px4`。原文中的 `receiver_state_sync_legacy.px4` 是原始示例，本目录只提供工具和说明。
3. 打开[烧录命令.txt](烧录命令.txt)，以实际工作目录、NX 地址、串口和交付固件文件名执行对应流程。使用 NX 时，将上传器和应用固件复制到同一烧录目录。
4. 按原文检查板 ID `1010`，等待写入和校验完成。应用固件的流程用于 `.px4`；bootloader `.bin` 有自己的交付流程。

`px_uploader.py` 是桌面 SAGE 烧录包中的上传器，保留文件头的 PX4 许可证。固件镜像、参数文件和版本交付记录由对应交付包管理。
