# Export the deck to PDF with PowerPoint (the guide prefers PDF). Run from anywhere.
$d = Split-Path -Parent $MyInvocation.MyCommand.Path
$pp = New-Object -ComObject PowerPoint.Application
$pr = $pp.Presentations.Open("$d\AegisOne_AeroHack_Final.pptx", $true, $false, $false)
$pr.SaveAs("$d\AegisOne_AeroHack_Final.pdf", 32)
$pr.Close(); $pp.Quit()
"exported $d\AegisOne_AeroHack_Final.pdf"
