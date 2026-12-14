# SAGE 固件与上位机烧录

**1214-1125 只更新 23002 的外部参数，沿用原固件。** 取消 CH10 解锁，保留 CH7 急停。已装同版固件时，拆桨后先设 `RC_MAP_ARM_SW=0`，核对写入后再设 `MAN_ARM_GESTURE=1` 和 `COM_KILL_DISARM=0`，保存重启并回读。只更新仓库或重刷固件不会改变已保存参数。急停上锁后拨回开关不能自动恢复动力，空中误触同样会失去动力。地面验证步骤见[版本说明](版本说明.txt)。

当前主固件：**SAGE-20261210-184058-ge526fe2bf9**，Board ID **1010**。
飞控经 /fmu/out/actuator_armed 发布 Commander 的实际解锁状态和手动 Kill 状态。配套上位机结合着陆状态，在空中、已解锁且 Kill 未接通时监测位置与速度一致性。 上位机按实际残差窗口报告质量。上位机通过 `quality=-1` 报告故障；在 QGC 使用 `COM_EXT_ODOM_ACT` 选择 0 关闭、1 告警、2 定高接管（无手动输入时受控下降）或 3 受控下降。默认 0。配置与升级步骤见 [版本说明](版本说明.txt)。

**历史配套按用户确认的12月7日ULog初始参数更新：35项变化、906项完整配置，13项同步机架默认。8S/8000mAh，历史对比见[当时35项差异](历史记录/1208-1754参数对比/35项差异.txt)。迁移旧值须审阅参数、保存重启回读；UART1/QGC与UART6/DDS保持。**

**历史水平速度更新：23002遥控水平速度、自动巡航与水平总上限均为2 m/s，垂直不改；MPC_POS_MODE保持“基于加速度”（4）。906项中仅三项水平速度不同于最新回读，需导入或按[版本说明](版本说明.txt)定向设置、保存重启回读。该参数记录为历史；当前硬同步开关版本需要升级主固件。**

当前完整参数对应 **23002：UART7 SBUS + UART8／TEL3 MAVLink57600**。UART1／TEL1 QGC921600（MAV_0）及UART6／TEL2 DDS921600保持；数传使用MAV_1。23001不导入本目录23002参数；23003已退役，新固件不再包含该机架。

**硬同步配置：SAGE_SYNC_EN默认Disabled（0），GPRMC/PPS/相机触发全关；设Enabled（1）保存重启恢复。完整配套共907项。详见版本说明。**

## 获取与更新

```sh
git clone https://github.com/channgan/sage-flash.git
cd sage-flash
```

以后在仓库目录运行：

```sh
git pull --ff-only
```

独立仓库无需初始化子模块。若使用small-tools中的sage-flash子模块，在small-tools根目录运行`git pull --ff-only`、`git submodule sync --recursive`及`git submodule update --init --recursive`。

## 烧录

- [烧录命令.txt](烧录命令.txt)：用户固定命令，只允许按实际目录调整文件夹名。Windows绝对目录、NX地址与COM/USB端口示例应按实际操作位置核对。NX经SSH登录后先`cd ~/sage-flash`，再运行文件中的NX命令。
- 根目录`apt_sage_default.px4`为最新已交付主固件，`px_uploader.py`为上传器。BIN/HEX为同次构建镜像，不是bootloader。
- [版本说明.txt](版本说明.txt)：本版升级、参数迁移与连接说明。
- [参数/](参数/)：23002完整907项双格式维护参数。
- [固件版本信息.json](固件版本信息.json)与`SHA256SUMS`：真实构建身份及文件校验。

固件通常保留旧保存值。升级时按版本说明定向更新并回读。校准有效且硬件/安装未变，无需为这次升级重新校准。完整参数会写RC端点与IMU槽位优先级，导入前核对是否适合本机。

## 可选的烧前／烧后对比

`sage_upgrade.py`保留原默认23001以兼容旧流程。**23002必须显式指定清单**，不要省略`--manifest`：

```sh
python3 sage_upgrade.py prepare --before before-export.params --firmware apt_sage_default.px4 --manifest SAGE参数与固件管理/boards/apt/sage/config/sbus_uart8/vehicle.json --session sessions/sage-23002
python3 sage_upgrade.py verify --session sessions/sage-23002 --after after-export.params
```

目录名`sbus_uart8`是23002的历史标识，当前接收机已改UART7。工具仅生成文件和对比，不自动烧录或写参数。烧前回传、单机校准、会话报告放在被Git忽略的`sessions/`中，不上传。维护快照来源为apx `cy-sage-1.17`；本次并未更新独立flight-config仓库。

版本已通过参数测试、编译、打包默认链及镜像校验，实机接收／数传和飞行仍待验证。旧版说明保存在[历史记录](历史记录/)。
