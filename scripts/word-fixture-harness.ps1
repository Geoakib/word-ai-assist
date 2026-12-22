[CmdletBinding()]
param(
  [string]$OutputDir = (Join-Path $env:TEMP 'word-ai-assist-fixtures')
)

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

$normalStyleId = -1    # wdStyleNormal
$headingStyleId = -2   # wdStyleHeading1
$formatDocx = 16       # wdFormatDocumentDefault (.docx)

$word = $null
$fixtureDoc = $null
$headingDoc = $null

function Assert-True {
  param([bool]$Condition, [string]$Message)
  if (-not $Condition) {
    throw "Assertion failed: $Message"
  }
  Write-Host "[PASS] $Message" -ForegroundColor Green
}

function Add-Paragraph {
  param($Document, [string]$Text, $Style = $null)
  $range = $Document.Content
  $range.Collapse(0) # wdCollapseEnd
  $range.InsertAfter($Text + [string][char]13)
  $paragraph = $Document.Paragraphs.Item($Document.Paragraphs.Count)
  if ($Style) {
    $paragraph.Style = $Style
  }
  return $paragraph
}

try {
  $word = New-Object -ComObject Word.Application
  $word.Visible = $false
  $word.DisplayAlerts = 0
  Write-Host "Word version: $($word.Version)"

  # ------------------------------------------------------------------ heading insertion behavior
  $headingDoc = $word.Documents.Add()
  $headingParagraph = $headingDoc.Paragraphs.Item(1)
  $headingParagraph.Range.Text = 'Heading Anchor'
  $headingParagraph.Style = $headingDoc.Styles.Item($headingStyleId)

  $endBeforeMark = $headingParagraph.Range.End - 1
  $insertRange = $headingDoc.Range($endBeforeMark, $endBeforeMark)
  $insertRange.InsertAfter([string][char]13 + 'Inserted after heading.')
  $insertedParagraph = $headingDoc.Paragraphs.Item(2)
  $baselineStyle = $insertedParagraph.Style.NameLocal
  Assert-True ($headingDoc.Paragraphs.Count -eq 2) "Paragraph-end insertion created exactly one new paragraph"
  Assert-True ($baselineStyle -eq $headingDoc.Styles.Item($headingStyleId).NameLocal) "Baseline reproduces heading style inheritance ($baselineStyle)"

  $insertedParagraph.Style = $headingDoc.Styles.Item($normalStyleId)
  Assert-True ($insertedParagraph.Style.NameLocal -eq $headingDoc.Styles.Item($normalStyleId).NameLocal) "Assigning Normal to the inserted paragraph removes the heading style"

  $headingDoc.Close(0)
  [void][Runtime.InteropServices.Marshal]::ReleaseComObject($headingDoc)
  $headingDoc = $word.Documents.Add()
  $headingOnly = $headingDoc.Paragraphs.Item(1)
  $headingOnly.Range.Text = 'Heading Anchor B'
  $headingOnly.Style = $headingDoc.Styles.Item($headingStyleId)

  $beforeRange = $headingDoc.Range($headingOnly.Range.Start, $headingOnly.Range.Start)
  $beforeRange.InsertAfter('Inserted before heading.' + [string][char]13)
  Assert-True ($headingDoc.Paragraphs.Count -eq 2) "Paragraph-start insertion created a preceding paragraph"
  $beforeParagraph = $headingDoc.Paragraphs.Item(1)
  Assert-True ($beforeParagraph.Range.Text -match 'Inserted before heading') "Insert-before text appears ahead of the heading"
  Assert-True ($beforeParagraph.Style.NameLocal -eq $headingDoc.Styles.Item($headingStyleId).NameLocal) "Baseline insert-before also inherits heading style"
  $beforeParagraph.Style = $headingDoc.Styles.Item($normalStyleId)
  Assert-True ($beforeParagraph.Style.NameLocal -eq $headingDoc.Styles.Item($normalStyleId).NameLocal) "Assigning Normal to the inserted pre-heading paragraph removes the heading style"

  # ------------------------------------------------------------------ fixture document
  Write-Host 'Building fixture document...'
  $fixtureDoc = $word.Documents.Add()
  $normal = $fixtureDoc.Styles.Item($normalStyleId)
  $heading = $fixtureDoc.Styles.Item($headingStyleId)

  $title = Add-Paragraph -Document $fixtureDoc -Text 'Word AI Assist Fixture' -Style $heading
  $methods = Add-Paragraph -Document $fixtureDoc -Text 'Methods Heading' -Style $heading
  $selectionParagraph = Add-Paragraph -Document $fixtureDoc -Text 'The results were good. The improvement was consistent across all trials.' -Style $normal
  $duplicateA = Add-Paragraph -Document $fixtureDoc -Text 'Duplicate target paragraph.' -Style $normal
  $duplicateB = Add-Paragraph -Document $fixtureDoc -Text 'Duplicate target paragraph.' -Style $normal
  $longText = ('Long selection boundary text with multiple clauses. ' * 8).Trim()
  $longParagraph = Add-Paragraph -Document $fixtureDoc -Text ($longText + "`rSecond line in the selection.") -Style $normal
  $afterTable = Add-Paragraph -Document $fixtureDoc -Text 'Paragraph after the table.' -Style $normal

  Write-Host 'Adding table, header, and footer...'
  $tableAnchor = $fixtureDoc.Paragraphs.Item($fixtureDoc.Paragraphs.Count).Range
  $table = $fixtureDoc.Tables.Add($tableAnchor, 2, 2)
  $table.Cell(1, 1).Range.Text = 'Table cell target'
  $table.Cell(1, 2).Range.Text = 'Column two'
  $table.Cell(2, 1).Range.Text = 'Row two'
  $table.Cell(2, 2).Range.Text = 'Value'
  $fixtureDoc.Sections.Item(1).Headers.Item(1).Range.Text = 'Header target text'
  $fixtureDoc.Sections.Item(1).Footers.Item(1).Range.Text = 'Footer target text'

  Assert-True ($fixtureDoc.Tables.Count -eq 1) "Fixture contains one table"
  Assert-True ($fixtureDoc.Tables.Item(1).Cell(1, 1).Range.Text.Trim([char]13,[char]7) -eq 'Table cell target') "Fixture table cell has target text"
  Assert-True ($fixtureDoc.Sections.Item(1).Headers.Item(1).Range.Text -match 'Header target text') "Fixture header has target text"
  Assert-True ($fixtureDoc.Paragraphs.Count -ge 7) "Fixture has body paragraphs for selection, duplicates, and long selection"

  $fixturePath = Join-Path $OutputDir 'word-ai-assist-fixture.rtf'
  $longCombined = $longText + ' Second line in the selection.'
  $rtf = @"
{\rtf1\ansi\deff0
{\fonttbl{\f0 Calibri;}}
{\stylesheet{\s0 Normal;}{\s1 Heading 1;}}
{\header\pard\s0 Header target text\par}
{\footer\pard\s0 Footer target text\par}
\pard\s1\b Word AI Assist Fixture\b0\par
\pard\s1\b Methods Heading\b0\par
\pard\s0 The results were good. The improvement was consistent across all trials.\par
\pard\s0 Duplicate target paragraph.\par
\pard\s0 Duplicate target paragraph.\par
\pard\s0 $longCombined\par
\trowd\trgaph108\trleft-108
\clbrdrt\brdrs\brdrw10 \clbrdrl\brdrs\brdrw10 \clbrdrb\brdrs\brdrw10 \clbrdrr\brdrs\brdrw10 \cellx4000
\clbrdrt\brdrs\brdrw10 \clbrdrl\brdrs\brdrw10 \clbrdrb\brdrs\brdrw10 \clbrdrr\brdrs\brdrw10 \cellx8000
\pard\intbl Table cell target\cell Column two\cell\row
\trowd\trgaph108\trleft-108
\clbrdrt\brdrs\brdrw10 \clbrdrl\brdrs\brdrw10 \clbrdrb\brdrs\brdrw10 \clbrdrr\brdrs\brdrw10 \cellx4000
\clbrdrt\brdrs\brdrw10 \clbrdrl\brdrs\brdrw10 \clbrdrb\brdrs\brdrw10 \clbrdrr\brdrs\brdrw10 \cellx8000
\pard\intbl Row two\cell Value\cell\row
\pard\s0 Paragraph after the table.\par
}
"@
  if (Test-Path -LiteralPath $fixturePath) {
    Remove-Item -LiteralPath $fixturePath -Force
  }
  [System.IO.File]::WriteAllText($fixturePath, $rtf, [System.Text.Encoding]::ASCII)
  Write-Host "[PASS] Fixture written: $fixturePath (COM fixture paragraphs=$($fixtureDoc.Paragraphs.Count), tables=$($fixtureDoc.Tables.Count))" -ForegroundColor Green
  Write-Host 'Note: SaveAs2 is intentionally not used because hidden Word SaveAs can block in automation.'
  Write-Host 'Manual Office.js checks against this fixture:'
  Write-Host '  1. Select the heading paragraph and insert after it -> inserted paragraph should be Normal, not Heading 1.'
  Write-Host '  2. Full doc scope with table present -> show the table-context warning.'
  Write-Host '  3. Select the long paragraph, move the cursor elsewhere, then Accept an insert_after proposal -> must target the selection boundary.'
  Write-Host '  4. Select text inside the table -> Selection scope edits must still work.'
} catch {
  Write-Host "[FAIL] line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)" -ForegroundColor Red
  exit 1
} finally {
  if ($headingDoc) {
    try { $headingDoc.Close(0) } catch {}
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($headingDoc)
  }
  if ($fixtureDoc) {
    try { $fixtureDoc.Close(0) } catch {}
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($fixtureDoc)
  }
  if ($word) {
    try { $word.Quit(0) } catch {}
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word)
  }
  [GC]::Collect()
  [GC]::WaitForPendingFinalizers()
}
exit 0
