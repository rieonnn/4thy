$ErrorActionPreference = 'Stop'
$base = 'http://localhost:8000'

Write-Host '1. Проверка доступности сервисов'
Invoke-RestMethod "$base/health" | ConvertTo-Json -Depth 5

$stamp = Get-Date -Format 'yyyyMMddHHmmss'
$operationId = "SMOKE-$stamp"
$checkNumber = "SMOKE-CHECK-$stamp"
$purchase = @{
    operation_id = $operationId
    type = 'purchase'
    customer_id = 'SMOKE-CUSTOMER'
    store_id = 'SMOKE-STORE'
    check_number = $checkNumber
    amount = '2490.00'
    occurred_at = (Get-Date).ToString('o')
} | ConvertTo-Json

Write-Host '2. Отправка покупки'
Invoke-RestMethod -Method Post -Uri "$base/operations" -ContentType 'application/json' -Body $purchase | ConvertTo-Json

Write-Host '3. Ожидание результата обработки'
$result = $null
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $result = Invoke-RestMethod "$base/operations/$operationId"
        break
    } catch {
        if ($_.Exception.Response.StatusCode.value__ -ne 404) { throw }
    }
}
if ($null -eq $result) { throw 'Операция не была обработана за отведённое время' }
$result | ConvertTo-Json -Depth 5
if ($result.status -ne 'applied' -or $result.points_delta -ne 124) {
    throw 'Неверный результат начисления: ожидалось applied и 124 балла'
}

Write-Host '4. Проверка счёта'
Invoke-RestMethod "$base/accounts/SMOKE-CUSTOMER" | ConvertTo-Json -Depth 8

Write-Host '5. Проверка уведомления'
Start-Sleep -Seconds 2
Invoke-RestMethod 'http://localhost:8001/notifications?customer_id=SMOKE-CUSTOMER' | ConvertTo-Json -Depth 5

Write-Host '6. Проверка статистики магазина'
Invoke-RestMethod 'http://localhost:8002/stores/SMOKE-STORE' | ConvertTo-Json -Depth 5

Write-Host 'Проверка завершена успешно.'
