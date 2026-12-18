import { api } from 'app/services/bis'
import type {
  EventCategory,
  EventGroupCategory,
  EventIntendedForCategory,
  QualificationCategory,
  User,
  UserSearch,
} from 'app/services/bisTypes'
import {
  FormInputError,
  FormSection,
  FormSectionGroup,
  FormSubsection,
  FullSizeElement,
  InfoBox,
  InlineSection,
  Label,
  Loading,
  SelectUnknownUser,
  SelectUnknownUsers,
} from 'components'
import { useShowMessage } from 'features/systemMessage/useSystemMessage'
import { useCurrentUser } from 'hooks/currentUser'
import { get, uniqBy } from 'lodash'
import { Fragment, useCallback, useEffect } from 'react'
import { Controller, FormProvider } from 'react-hook-form'
import { joinAnd } from 'utils/helpers'
import { canUserSaveEventForOtherOrganizer } from 'utils/roles'
import { required } from 'utils/validationMessages'
import { MethodsShapes } from '..'
import {
  canBeMainOrganizer,
  getRequiredQualifications,
} from '../../../utils/validateQualifications'

export const OrganizerStep = ({
  methods,
  mainOrganizerDependencies,
  isNotOnWeb,
  isWeekendEvent,
  isCamp,
  isInternalSectionMeeting,
  hasRegistrationForm,
}: {
  methods: MethodsShapes['organizers']
  mainOrganizerDependencies: {
    intended_for?: EventIntendedForCategory
    group?: EventGroupCategory
    category?: EventCategory
    start?: string
  }
  isNotOnWeb: boolean
  isWeekendEvent: boolean
  isCamp: boolean
  isInternalSectionMeeting: boolean
  hasRegistrationForm: boolean
}) => {
  const { control, watch, trigger, register, setValue, getValues } = methods
  const { data: allQualifications } =
    api.endpoints.readQualifications.useQuery(undefined)

  const { data: currentUser } = useCurrentUser()

  const showMessage = useShowMessage()
  const showBirthdayError = useCallback(
    (message: string) =>
      showMessage({
        type: 'error',
        message: 'Nepodařilo se přidat uživatele',
        detail: message,
      }),
    [showMessage],
  )

  const getDisabledMainOrganizer = useCallback(
    (user: User | UserSearch) => {
      if ('id' in user) {
        try {
          if (
            canBeMainOrganizer(
              mainOrganizerDependencies,
              user,
              allQualifications!.results,
            )
          )
            return ''
          else return 'Unexpected Error'
        } catch (error) {
          if (error instanceof Error) return error.message
          else throw error
        }
      } else {
        return ''
      }
    },
    [allQualifications, mainOrganizerDependencies],
  )
  const getMainOrganizerLabel = useCallback(
    (user: User | UserSearch) =>
      user.display_name +
      ('id' in user
        ? ` (${
            user.qualifications
              .filter(
                q =>
                  new Date(q.valid_since) <= new Date() &&
                  new Date() <= new Date(q.valid_till),
              )
              .map(q => q.category.name)
              .join(', ') || '—'
          })`
        : ''),
    [],
  )
  /**
   * Automatically fill organizer team
   * and revalidate
   */
  useEffect(() => {
    const subscription = watch((data, { name }) => {
      if (
        name === 'main_organizer' ||
        name === 'other_organizers' ||
        name === 'cooks'
      ) {
        const mainOrganizer = get(data, 'main_organizer')
        const otherOrganizers = get(data, 'other_organizers', [])
        const cooks = get(data, 'cooks', [])

        const team = uniqBy(
          [mainOrganizer, ...otherOrganizers, ...cooks],
          'id',
        ).filter(org => Boolean(org)) as User[]

        const teamString = joinAnd(
          team.map(org => org.nickname || org.first_name),
        )

        if (get(data, 'propagation.organizers') !== teamString)
          setValue('propagation.organizers', teamString)
      }
    })
    return subscription.unsubscribe
  }, [getValues, setValue, watch])

  /**
   * Keep each person in one picker: the main organizer leaves the team,
   * and picking a team member as a cook moves them to Kuchařstvo, and the
   * other way round
   */
  useEffect(() => {
    const dropUsers = (
      field: 'other_organizers' | 'cooks',
      ids: (string | undefined)[],
    ) => {
      const users = getValues(field)
      const remaining = users.filter(({ id }) => !ids.includes(id))
      if (remaining.length !== users.length) setValue(field, remaining)
    }
    const subscription = watch((data, { name }) => {
      if (name === 'main_organizer')
        dropUsers('other_organizers', [data.main_organizer?.id])
      if (name === 'cooks')
        dropUsers(
          'other_organizers',
          get(data, 'cooks', []).map(user => user?.id),
        )
      if (name === 'other_organizers')
        dropUsers(
          'cooks',
          get(data, 'other_organizers', []).map(user => user?.id),
        )
    })
    return subscription.unsubscribe
  }, [getValues, setValue, watch])

  const getDisabledTeamMember = useCallback(
    (user: User | UserSearch) =>
      'id' in user && user.id === getValues('main_organizer')?.id
        ? 'Už je hlavní organizátor/ka.'
        : '',
    [getValues],
  )

  // trigger validation of organizer team when main_organizer is changed
  // to check whether current user is in the team
  useEffect(() => {
    const subscription = watch((data, { name }) => {
      if (methods.formState.isSubmitted) {
        if (name === 'main_organizer' || name === 'cooks')
          trigger('other_organizers')
        if (
          name === 'main_organizer' ||
          name === 'other_organizers' ||
          name === 'cooks'
        )
          trigger('propagation.organizers')
        if (name === 'propagation.contact_email')
          trigger('propagation.contact_phone')
        if (name === 'propagation.contact_phone')
          trigger('propagation.contact_email')
      }
    })

    return () => subscription.unsubscribe()
  }, [methods.formState.isSubmitted, trigger, watch])

  if (!(allQualifications && currentUser))
    return <Loading>Připravujeme formulář</Loading>

  // TODO We may want to use this later to autofill contact info
  // "Mohu vybrat "stejná jako hlavní organizátor" nebo člověka z selectu. Jeho údaje se propíšou do kontaktních údajů. Ty by si ale měl mít možnost upravit, přepsat atd. Zároveň by mělo být možné kontaktní údaje vepsat ručně bez toho, aniž bych vybrala konkrétního uživatele z selectu nebo zaškrtla "stejná jako hlavní organizátor"
  // https://github.com/hnuti-brontosaurus/bis-frontend/pull/234#discussion_r1134000050
  // const contactPerson: User | undefined = watch('contactPersonIsMainOrganizer')
  //   ? watch('main_organizer')
  //   : watch('propagation.contact_person')

  const requiredQualifications = getRequiredQualifications(
    mainOrganizerDependencies,
  ).map(slug =>
    allQualifications.results.find(q => q.slug === slug),
  ) as QualificationCategory[]

  const isOvernight =
    (isWeekendEvent || isCamp) && !(isWeekendEvent && isInternalSectionMeeting)
  let sectionStartIndex = isNotOnWeb ? 12 : isOvernight ? 22 : 20
  if (hasRegistrationForm) {
    sectionStartIndex += 1
  }

  return (
    <FormProvider {...methods}>
      <form>
        <FormSectionGroup startIndex={sectionStartIndex}>
          <FormSection
            header="Hlavní organizátor/ka"
            required
            help="Hlavní organizátor musí mít náležité kvalifikace a za celou akci zodpovídá. Je nutné zadávat hlavního organizátora do BIS před akcí, aby měl automaticky sjednané pojištění odpovědnosti za škodu a úrazové pojištění."
          >
            <FullSizeElement>
              <InfoBox>
                Hlavní organizátor/ka pro akci{' '}
                <i>
                  {mainOrganizerDependencies.group?.name ?? '—'} &middot;{' '}
                  {mainOrganizerDependencies.category?.name ?? '—'} &middot;{' '}
                  {mainOrganizerDependencies.intended_for?.name ?? '—'}
                </i>{' '}
                {requiredQualifications.length === 0 ? (
                  <>nemusí mít žádnou kvalifikaci</>
                ) : (
                  <>
                    musí mít kvalifikaci{' '}
                    {requiredQualifications.map(({ name, slug }) => (
                      <Fragment key={slug}>
                        <i>{name}</i> nebo{' '}
                      </Fragment>
                    ))}
                    kvalifikaci nadřazenou
                  </>
                )}
                , musí mít minimálně 18 let a aktivní členství v roce konání
                akce. Nedříve musíte zadat datum konání akce, aby bylo možné
                kvalifikaci ověřit.
              </InfoBox>
              <FormInputError>
                <Controller
                  name="main_organizer"
                  control={control}
                  rules={{
                    required,
                    validate: async user => {
                      try {
                        return canBeMainOrganizer(
                          mainOrganizerDependencies,
                          user,
                          allQualifications.results,
                        )
                      } catch (e) {
                        if (e instanceof Error) return e.message
                        else return 'Exception...'
                      }
                    },
                  }}
                  render={({ field }) => (
                    <SelectUnknownUser
                      {...field}
                      onBirthdayError={showBirthdayError}
                      getDisabled={getDisabledMainOrganizer}
                      getLabel={getMainOrganizerLabel}
                    />
                  )}
                />
              </FormInputError>
            </FullSizeElement>
          </FormSection>
          <FormSection
            header="Organizační tým"
            help="Vyberte jména dalších organizátorů. Organizátory je možné ještě připojistit na úrazové pojištění a pojištění odpovědnosti za škodu."
          >
            {/* TODO make sure that event creator adds themself here or as main organizer, so they can edit the event */}
            <FullSizeElement>
              <FormInputError>
                <Controller
                  name="other_organizers"
                  control={control}
                  render={({ field }) => (
                    <SelectUnknownUsers
                      {...field}
                      onBirthdayError={showBirthdayError}
                      getDisabled={getDisabledTeamMember}
                    />
                  )}
                  rules={{
                    validate: organizers => {
                      const isMainOrganizer =
                        getValues('main_organizer')?.id === currentUser.id
                      const isOrganizer = [
                        ...organizers,
                        ...getValues('cooks'),
                      ].some(org => org.id === currentUser.id)
                      // people with zc access can save without being in team
                      // this will be really painful though
                      // they can save event which they won't be allowed to read :(
                      // but it is a requirement
                      const isAllowedWithoutOrganizing =
                        canUserSaveEventForOtherOrganizer(currentUser)

                      return (
                        isAllowedWithoutOrganizing ||
                        isMainOrganizer ||
                        isOrganizer ||
                        'Musíš být v organizátorském týmu.'
                      )
                    },
                  }}
                />
              </FormInputError>
            </FullSizeElement>
            <FormSubsection
              header="Kuchařstvo"
              help="Kdo na akci vaří. Kuchaři patří do organizačního týmu, mají stejná práva i pojištění."
            >
              <FullSizeElement>
                <FormInputError>
                  <Controller
                    name="cooks"
                    control={control}
                    render={({ field }) => (
                      <SelectUnknownUsers
                        {...field}
                        onBirthdayError={showBirthdayError}
                      />
                    )}
                  />
                </FormInputError>
              </FullSizeElement>
            </FormSubsection>
            {!isNotOnWeb && (
              <FormSubsection
                header="Těší se na Tebe..."
                onWeb
                required
                help="Takto se organizační tým zobrazí na webu. Pole můžeš nechat vyplněno automaticky, nebo změnit podle potřeby."
              >
                <FullSizeElement>
                  <FormInputError>
                    <input
                      type="text"
                      {...register('propagation.organizers', { required })}
                    />
                  </FormInputError>
                </FullSizeElement>
              </FormSubsection>
            )}
          </FormSection>
          {!isNotOnWeb && (
            <>
              <FormSection header="Kontaktní údaje" required onWeb>
                {/* TODO we may want to use this later, to autofill contact info */
                /*
                <label className="checkboxLabel">
                  <input
                    type="checkbox"
                    {...register('contactPersonIsMainOrganizer')}
                  />{' '}
                  stejná jako hlavní organizátor
                </label>
                {!watch('contactPersonIsMainOrganizer') && (
                  <FullSizeElement>
                    <FormInputError>
                      <Controller
                        name="propagation.contact_person"
                        control={control}
                        rules={{ required }}
                        render={({ field }) => (
                          <SelectUnknownUser
                            {...field}
                            onBirthdayError={message =>
                              showMessage({
                                type: 'error',
                                message: 'Nepodařilo se přidat uživatele',
                                detail: message,
                              })
                            }
                          />
                        )}
                      />
                    </FormInputError>
                  </FullSizeElement>
                )} */}
                <InlineSection>
                  <Label htmlFor="propagation.contact_name">
                    Jméno kontaktní osoby
                  </Label>
                  <FormInputError>
                    <input
                      type="text"
                      id="propagation.contact_name"
                      {...register('propagation.contact_name', { required })}
                    />
                  </FormInputError>
                </InlineSection>
                <InlineSection>
                  <Label htmlFor="propagation.contact_email">
                    Kontaktní email
                  </Label>
                  <FormInputError>
                    <input
                      id="propagation.contact_email"
                      type="email"
                      {...register('propagation.contact_email', {
                        validate: value =>
                          value || watch('propagation.contact_phone')
                            ? true
                            : 'Vyplňte buď kontaktní email nebo telefon',
                      })}
                    />
                  </FormInputError>
                </InlineSection>
                <InlineSection>
                  <Label htmlFor="propagation.contact_phone">
                    Kontaktní telefon
                  </Label>
                  <FormInputError>
                    <input
                      id="propagation.contact_phone"
                      type="tel"
                      {...register('propagation.contact_phone', {
                        validate: value =>
                          value || watch('propagation.contact_email')
                            ? true
                            : 'Vyplňte buď kontaktní email nebo telefon',
                      })}
                    />
                  </FormInputError>
                </InlineSection>
              </FormSection>
            </>
          )}
        </FormSectionGroup>
      </form>
    </FormProvider>
  )
}
