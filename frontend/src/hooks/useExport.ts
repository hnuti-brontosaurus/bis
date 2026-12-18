import { useAppSelector } from 'app/hooks'
import { selectAuthToken } from 'features/auth/authSlice'
import { useShowMessage } from 'features/systemMessage/useSystemMessage'
import { useState } from 'react'

/**
 * Export file from api
 * To make request we don't use rtk-query because we don't want to cache the whole file
 * endpoint is made using authenticated GET request to the API
 * @param getUrl - function that accepts params and generates api endpoint URL
 * @returns function that runs the export, and progress indication
 */
export const useExport = <T>(getUrl: (props: T) => string) => {
  const token = useAppSelector(selectAuthToken)
  const showMessage = useShowMessage()
  const [isLoading, setIsLoading] = useState(false)

  const exportFile = async (props: T) => {
    setIsLoading(true)
    try {
      const response = await fetch(getUrl(props), {
        method: 'GET',
        headers: { authorization: `Token ${token}` },
      })

      if (!response.ok) {
        showMessage({
          type: 'error',
          message: 'Soubor se nepodařilo stáhnout',
          detail: `Server odpověděl ${response.status}, zkus to prosím znovu.`,
        })
        return
      }

      const blob = await response.blob()
      const url = globalThis.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = getFileName(response)

      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
    } finally {
      setIsLoading(false)
    }
  }

  return [exportFile, { isLoading }] as const
}

// Django sends a non-ASCII name only as RFC 5987 `filename*=utf-8''<percent-encoded>`
const getFileName = (response: Response) => {
  const disposition = response.headers.get('Content-Disposition')!
  const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)
  if (encoded) return decodeURIComponent(encoded[1])
  return disposition.match(/filename="(.+)"/)![1].replace(/\\(.)/g, '$1')
}
