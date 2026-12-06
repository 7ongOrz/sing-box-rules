# sing-box-rules

Derived from https://github.com/Toperlock/sing-box-geosite

在links.txt添加规则集，自动生成 sing-box Source Format。fork后自己添加想要转换的规则集。生成结果发布到 `release` 分支。

`links.txt` 每行使用 `规则名称 URL`，以空白分隔，规则名称不带扩展名。例如：

```text
OpenAI https://magicrule.pages.dev/data/_shared/artifacts/OpenAI_rules_194f9925afa57744.list
```

输出为 `OpenAI.json` 和 `OpenAI.srs`，不受上游文件名影响。空行及以 `#` 开头的注释行会被忽略。

工作流使用带有 `self-hosted`、`linux`、`x64`、`rules-builder` 标签的自托管 runner，当前运行在 GitHub 官方 runner 容器中。fork 后需要配置对应的 runner，或自行调整工作流的执行环境。

发布所需的 `contents: write` 权限已在工作流中声明，无需将仓库的默认 Workflow permissions 设置为读写权限。sing-box 编译器和 Python 虚拟环境放在任务临时目录，生成文件会在任务结束时清理。

规则集源文件写法eg:

```json
{
  "tag": "geosite-openai",
  "type": "remote",
  "format": "source",
  "url": "https://raw.githubusercontent.com/7ongOrz/sing-box-rules/release/OpenAI.json",
  "download_detour": "auto"
}
```

# 致谢（排名不分先后）

[@izumiChan16](https://github.com/izumiChan16)

[@ifaintad](https://github.com/ifaintad)

[@NobyDa](https://github.com/NobyDa)

[@blackmatrix7](https://github.com/blackmatrix7)

[@DivineEngine](https://github.com/DivineEngine)

[@Toperlock](https://github.com/Toperlock)
