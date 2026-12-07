export const PERMISSIONS = [
  ['feedback', 'Geri bildirim yazma'],
  ['correct', 'Nokta ve maske düzeltme'],
  ['report', 'Rapor oluşturma'],
  ['dicom', 'Orijinal DICOM indirme'],
  ['download', 'Sonuç ve rapor indirme'],
]

export const VIEW_ONLY = { feedback: false, correct: false, report: false, dicom: false, download: false }
export function sideLabel(side) {
  if (side === 'left') return 'Sol ayak'
  if (side === 'right') return 'Sağ ayak'
  return 'Lateral görünüm'
}

const dateFormat = new Intl.DateTimeFormat('tr-TR', {
  dateStyle: 'medium',
  timeZone: 'Europe/Istanbul',
})

export function dateLabel(date) {
  return dateFormat.format(new Date(date))
}

export async function isDicomFile(file) {
  if (!file?.size) return false
  if (/\.(dcm|dicom)$/i.test(file.name) || file.type === 'application/dicom') return true
  const header = await file.slice(128, 132).text()
  return header === 'DICM'
}

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1500)
}
