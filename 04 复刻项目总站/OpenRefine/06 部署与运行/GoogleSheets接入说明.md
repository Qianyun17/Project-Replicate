# F009 Google Sheets 凭据（本机）

凭据文件（含密钥，不入库）：

`~/Library/Application Support/OpenRefine/gdata-credentials.env`

启动（读入凭据后带 JVM 参数打开原版）：

`~/Library/Application Support/OpenRefine/启动带Google.command`

Google Cloud 需启用：Sheets API、Drive API。  
OAuth 客户端允许：

- 来源：`http://127.0.0.1:3333`
- 回调：`http://127.0.0.1:3333/extension/gdata/authorized`
