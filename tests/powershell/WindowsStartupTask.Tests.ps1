Describe 'Windows startup task lifecycle' {
  BeforeAll {
    . (Join-Path $PSScriptRoot 'PesterCompat.ps1')
    . (Join-Path $env:DOTFILES_TEST_RENDER_DIR 'windows-startup-task.ps1')
  }

  BeforeEach {
    Mock New-StartupTaskDefinition { 'task' }
    Mock Get-StartupTask { $null }
    Mock Register-StartupTask {}
  }

  It 'returns without task commands when the startup script is missing' {
    $missing = Join-Path $TestDrive 'missing.ps1'

    Invoke-StartupTaskRegistration -ScriptPath $missing -StartupDir $TestDrive -CurrentUser 'fixture\user' -WarningAction SilentlyContinue

    Assert-MockCalled New-StartupTaskDefinition -Scope It -Times 0 -Exactly
    Assert-MockCalled Register-StartupTask -Scope It -Times 0 -Exactly
  }

  It 'registers a missing task and removes stale fallback files' {
    $scriptPath = Join-Path $TestDrive 'Start Wsl Pageant.ps1'
    Set-Content -LiteralPath $scriptPath -Value '# fixture'
    Set-Content -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.cmd') -Value 'fixture'
    Set-Content -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.vbs') -Value 'fixture'

    Invoke-StartupTaskRegistration -ScriptPath $scriptPath -StartupDir $TestDrive -CurrentUser 'fixture\user'

    Assert-MockCalled Register-StartupTask -Scope It -Times 1 -Exactly
    Assert-Equal (Test-Path -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.cmd')) $false
    Assert-Equal (Test-Path -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.vbs')) $false
  }

  It 'forces replacement when the task already exists' {
    $scriptPath = Join-Path $TestDrive 'Start-WslSshPageant.ps1'
    Set-Content -LiteralPath $scriptPath -Value '# fixture'
    Mock Get-StartupTask { 'existing' }

    Invoke-StartupTaskRegistration -ScriptPath $scriptPath -StartupDir $TestDrive -CurrentUser 'fixture\user'

    Assert-MockCalled Register-StartupTask -Scope It -Times 1 -Exactly -ParameterFilter { $Force }
  }

  It 'writes a quoted VBS fallback on access denied' {
    $scriptPath = Join-Path $TestDrive 'Start Wsl Pageant.ps1'
    Set-Content -LiteralPath $scriptPath -Value '# fixture'
    Mock Register-StartupTask { throw 'Access is denied' }
    Mock Get-Command { [pscustomobject]@{ Source = 'C:\Program Files\PowerShell\7\pwsh.exe' } } -ParameterFilter { $Name -eq 'pwsh.exe' }

    Invoke-StartupTaskRegistration -ScriptPath $scriptPath -StartupDir $TestDrive -CurrentUser 'fixture\user' -WarningAction SilentlyContinue

    $content = Get-Content -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.vbs') -Raw
    Assert-Matches $content 'C:\\Program Files\\PowerShell\\7\\pwsh\.exe'
    Assert-Matches $content 'Start Wsl Pageant\.ps1'
    Assert-Matches $content 'RestartPageant'
  }

  Context 'when access is denied and a task already exists' {
    BeforeEach {
      $script:deniedScript = Join-Path $TestDrive 'Start-WslSshPageant.ps1'
      $script:deniedVbs = Join-Path $TestDrive 'Start-WslSshPageant.vbs'
      $script:deniedCmd = Join-Path $TestDrive 'Start-WslSshPageant.cmd'
      Set-Content -LiteralPath $script:deniedScript -Value '# fixture'
      Set-Content -LiteralPath $script:deniedVbs -Value 'stale'
      Set-Content -LiteralPath $script:deniedCmd -Value 'stale'
      Mock New-StartupTaskDefinition {
        [pscustomobject]@{ Actions = @([pscustomobject]@{ Execute = 'pwsh.exe'; Arguments = '-File current' }) }
      }
      Mock Register-StartupTask { throw 'Access is denied' }
      Mock Write-Warning {}
    }

    It 'keeps an enabled matching task and removes fallback files silently' {
      Mock Get-StartupTask {
        [pscustomobject]@{ State = 'Ready'; Actions = @([pscustomobject]@{ Execute = 'pwsh.exe'; Arguments = '-File current' }) }
      }

      Invoke-StartupTaskRegistration -ScriptPath $script:deniedScript -StartupDir $TestDrive -CurrentUser 'fixture\user'

      Assert-Equal (Test-Path -LiteralPath $script:deniedVbs) $false
      Assert-Equal (Test-Path -LiteralPath $script:deniedCmd) $false
      Assert-MockCalled Write-Warning -Scope It -Times 0 -Exactly
    }

    It 'keeps an enabled task with outdated arguments and asks for an elevated apply' {
      Mock Get-StartupTask {
        [pscustomobject]@{ State = 'Ready'; Actions = @([pscustomobject]@{ Execute = 'pwsh.exe'; Arguments = '-File old' }) }
      }

      Invoke-StartupTaskRegistration -ScriptPath $script:deniedScript -StartupDir $TestDrive -CurrentUser 'fixture\user'

      Assert-Equal (Test-Path -LiteralPath $script:deniedVbs) $false
      Assert-Equal (Test-Path -LiteralPath $script:deniedCmd) $false
      Assert-MockCalled Write-Warning -Scope It -Times 1 -Exactly -ParameterFilter { $Message -match 'out of date.*elevated' }
    }

    It 'keeps an enabled task with an outdated executable and asks for an elevated apply' {
      Mock Get-StartupTask {
        [pscustomobject]@{ State = 'Ready'; Actions = @([pscustomobject]@{ Execute = 'powershell.exe'; Arguments = '-File current' }) }
      }

      Invoke-StartupTaskRegistration -ScriptPath $script:deniedScript -StartupDir $TestDrive -CurrentUser 'fixture\user'

      Assert-Equal (Test-Path -LiteralPath $script:deniedVbs) $false
      Assert-MockCalled Write-Warning -Scope It -Times 1 -Exactly -ParameterFilter { $Message -match 'out of date.*elevated' }
    }

    It 'writes the fallback when the existing task is disabled' {
      Mock Get-StartupTask {
        [pscustomobject]@{ State = 'Disabled'; Actions = @([pscustomobject]@{ Execute = 'pwsh.exe'; Arguments = '-File current' }) }
      }

      Invoke-StartupTaskRegistration -ScriptPath $script:deniedScript -StartupDir $TestDrive -CurrentUser 'fixture\user'

      Assert-Matches (Get-Content -LiteralPath $script:deniedVbs -Raw) 'RestartPageant'
      Assert-Equal (Test-Path -LiteralPath $script:deniedCmd) $false
      Assert-MockCalled Write-Warning -Scope It -Times 1 -Exactly -ParameterFilter { $Message -match 'is disabled' }
    }

    It 'leaves no fallback after an elevated apply followed by a non-elevated apply' {
      $script:registeredTask = $null
      Mock Get-StartupTask { $script:registeredTask }
      Mock Register-StartupTask {
        $script:registeredTask = [pscustomobject]@{ State = 'Ready'; Actions = $Task.Actions }
      }
      Invoke-StartupTaskRegistration -ScriptPath $script:deniedScript -StartupDir $TestDrive -CurrentUser 'fixture\user'
      Assert-Equal (Test-Path -LiteralPath $script:deniedVbs) $false

      Mock Register-StartupTask { throw 'Access is denied' }
      Invoke-StartupTaskRegistration -ScriptPath $script:deniedScript -StartupDir $TestDrive -CurrentUser 'fixture\user'

      Assert-Equal (Test-Path -LiteralPath $script:deniedVbs) $false
      Assert-Equal (Test-Path -LiteralPath $script:deniedCmd) $false
      Assert-MockCalled Write-Warning -Scope It -Times 0 -Exactly
    }
  }

  It 'uses Windows PowerShell when pwsh is unavailable' {
    Mock Get-Command { $null } -ParameterFilter { $Name -eq 'pwsh.exe' }
    $scriptPath = Join-Path $TestDrive 'Start-WslSshPageant.ps1'

    Write-StartupVbs -TargetScript $scriptPath -StartupDir $TestDrive -WarningAction SilentlyContinue

    Assert-Matches (Get-Content -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.vbs') -Raw) 'powershell\.exe'
  }

  It 'propagates non-access-denied registration failures' {
    $scriptPath = Join-Path $TestDrive 'Start-WslSshPageant.ps1'
    Set-Content -LiteralPath $scriptPath -Value '# fixture'
    Remove-StartupFallback -StartupDir $TestDrive
    Mock Register-StartupTask { throw 'service unavailable' }

    $threw = $false
    try {
      Invoke-StartupTaskRegistration -ScriptPath $scriptPath -StartupDir $TestDrive -CurrentUser 'fixture\user'
    } catch {
      $threw = $true
    }
    Assert-Equal $threw $true
    Assert-Equal (Test-Path -LiteralPath (Join-Path $TestDrive 'Start-WslSshPageant.vbs')) $false
  }

  It 'passes the rendered script path through the production entrypoint' {
    Mock Invoke-StartupTaskRegistration {}

    Invoke-WindowsStartupTaskEntrypoint

    Assert-MockCalled Invoke-StartupTaskRegistration -Scope It -Times 1 -Exactly -ParameterFilter { $ScriptPath -eq $script:scriptPath }
  }
}
