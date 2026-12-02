# SAGE 烧录仓库维护规则

- 用户2026-12-02明确本独立仓库公开；每次SAGE交付同步对应固件、完整参数、版本说明、校验清单和固定烧录命令，并推送main。随后更新small-tools的Sage-Firmware-Upload子模块指针并推送；源码apx推送不等于本仓库已交付。
- 烧录命令.txt使用apx Tools/templates/sage/烧录命令.txt用户模板，仅替换实际文件夹名，保留正文、编码、换行，不以版本摘要覆盖。旧正文先归档，版本信息写版本说明.txt。此次文件夹名sage-firmware-upload对应默认git clone目录；作为small-tools子模块时目录名不同，可仅调整目录名。
- 固件保持真实构建身份，不因说明更新重新编译。根目录主固件与参数是当前23002配套；23001/23003清单独立保存，禁止混导。UART1/QGC和UART6/DDS连接不得更改。
- 不提交sessions、原始实机导出、单机校准、凭据。校验PX4/BIN/HEX及双参数格式一致，更新SHA256SUMS。
