param([string]$Name = "AegisOne_AeroHack_Final")
# Export the deck to PDF with PowerPoint (the guide prefers PDF). Run from anywhere.
# If PowerPoint is already open with other decks, it is left open.
$d = Split-Path -Parent $MyInvocation.MyCommand.Path
$pp = New-Object -ComObject PowerPoint.Application
$pr = $pp.Presentations.Open("$d\$Name.pptx", $true, $false, $false)
$pr.SaveAs("$d\$Name.pdf", 32)
$pr.Close()
if ($pp.Presentations.Count -eq 0) { $pp.Quit() }
"exported $d\$Name.pdf"
