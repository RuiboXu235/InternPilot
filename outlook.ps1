$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$app=New-Object -ComObject Outlook.Application
$items=$app.GetNamespace("MAPI").GetDefaultFolder(6).Items
$items.Sort("[ReceivedTime]",$true)
$list=@(for($i=1;$i -le [Math]::Min(300,$items.Count);$i++){
 $m=$items.Item($i)
 if($m.Class -ne 43){continue}
 if($m.ReceivedTime -lt (Get-Date).AddDays(-45)){break}
 if($m.Subject -notmatch 'appl|interview|assessment|candid|opportunity|offer|position|jobs|handshake|linkedin|indeed|intern|recruit|next steps'){continue}
 $body=[string]$m.HTMLBody
 @{html=$true;subject=[string]$m.Subject;sender=[string]$m.SenderEmailAddress;day=$m.ReceivedTime.ToString("yyyy-MM-dd");body=$body.Substring(0,[Math]::Min(350000,$body.Length))}
})
ConvertTo-Json -InputObject $list -Compress
