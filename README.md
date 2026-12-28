# submate 字幕管家

给网盘 STRM / Emby / Jellyfin / 飞牛影视库补中文字幕的轻量工具。

ChineseSubFinder 停更之后，缺中字成了网盘影视库最常见的坑：片子刮削好了、海报墙有了，点开没字幕。submate 专治这个：

- **缺字幕巡检**：扫描影视库（含 `.strm` / `.cas`），列出没有中文字幕的电影和剧集
- **字幕池自动匹配**：把下载好的字幕扔进字幕池目录，按剧名 + 季集（SxxEyy）自动匹配，改成 Emby 认的 `.chs.srt` 命名写入媒体目录
- **编码自动修复**：GBK / Big5 字幕自动转 UTF-8，告别乱码
- **射手网下载（可选）**：本地视频文件可按文件哈希从射手网拉字幕（`--shooter`）
- **Web 界面**：打开网页看缺字幕清单，一键补齐；绝不覆盖已有文件
- 零依赖（Python 标准库），镜像小，NAS 友好

## 快速开始

```yaml
services:
  submate:
    image: tianjian518/submate:latest
    container_name: submate
    restart: unless-stopped
    ports:
      - "8765:8765"
    environment:
      - TZ=Asia/Shanghai
    volumes:
      - /你的影视库目录:/media
      - /你的字幕池目录:/subs
```

启动后打开 `http://你的NAS_IP:8765`，看缺字幕清单，把字幕文件放进字幕池目录，点「一键补齐」。

命令行用法：

```bash
docker run --rm -v /影视库:/media -v /字幕池:/subs tianjian518/submate \
  python -m submate scan --media /media --pool /subs --apply
```

## 说明

- 本项目只管理你自己拥有的媒体文件和字幕文件，不提供任何影视资源
- 匹配只写新文件、不覆盖、不删除，写错了删掉 `.chs` 字幕即可回滚
- STRM/CAS 文件没有本地内容，射手网哈希下载只对本地视频文件有效；STRM 库请用字幕池匹配

## 付费支持 / 代部署服务

不会部署、匹配不上、想把字幕管家接进你现有的 BigPan / casgen / Emby 影视库？可以找作者远程代部署，调不通不收费。

- 远程代部署：99 元起（NAS / 飞牛 / 群晖 / 绿联均可）
- 优先答疑：29.9 元/月
- 支持者：9.9 元/月，支持持续开发维护

联系方式 / 下单入口：[爱发电主页](https://afdian.com/a/tianjian)
