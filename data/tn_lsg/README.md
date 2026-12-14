# Tamil Nadu local government data for Care

Use [tamil_nadu_lsg.csv](tamil_nadu_lsg.csv) with Care's [government organisation importer](../../care/emr/management/commands/load_govt_organization_csv.py). It covers all 38 districts and contains 111,490 distinct ward paths.

| Branch | Care path below district | CSV rows |
| --- | --- | ---: |
| Rural | Block Panchayat → Grama Panchayat → Habitation label | 98,761 |
| Urban | Corporation, Municipality or Town Panchayat → Ward | 12,729 |

**Habitation is a display label for a numbered LGD ward under a Grama Panchayat.** The records do not establish settlement locations, names or boundaries. For example, Agaram under Annagramam in Cuddalore has the label `Habitation 1` for LGD ward 1027961. Care adds its numeric prefix and stores the type as `ward`. Urban ward names are unchanged.

## Import

For a new Tamil Nadu hierarchy, run the following command in the Care backend. The CSV must be reachable from the backend. Test on staging before using a live database.

```sh
python manage.py load_govt_organization_csv https://raw.githubusercontent.com/ohcnetwork/care/data/tamil-nadu-lsg/data/tn_lsg/tamil_nadu_lsg.csv
```

**Do not run the stock command over an earlier import with different names.** Care includes the name in the ward lookup, so a change from `Ward 1` to `Habitation 1` can create a duplicate. Use a display-only change for existing records or reconcile them by parent and ward number before import.

Only the seven-column CSV above is a direct input to this command. Care requires at least one ward for a parent to appear in a fresh CSV import. [Parents without wards](parents_without_wards.csv) lists 93 Grama Panchayats, four unions without mapped Grama Panchayats and Gandarvakottai Town Panchayat for separate handling. No synthetic wards were added.

## Sources and limitations

- The Tamil Nadu [Local Government Directory](https://lgdirectory.gov.in/) exports dated 14 December 2026 provide districts, urban bodies, urban wards, rural bodies and village links. The 8 December 2026 [LGD mirror](https://ramseraph.github.io/opendata/lgd/data/metadata.pages.55843088a47544d030600a6c.json) supplies rural wards, district panchayat links and urban district coverage. Rural body names, codes, types and parents, urban bodies and urban ward keys and labels were reconciled against the exports.
- Rural parentage follows Panchayat Samitis. District and union electoral wards are excluded. [District mapping](audit/district_mapping.csv) documents the Mayiladuthurai correction supported by all 272 associated village links.
- [Ward crosswalk](audit/ward_crosswalk.csv) retains original source names, numbers and codes. Six Sozhanganur ward numbers each have two LGD codes with the same name. Each pair occupies one Care row. The crosswalk preserves both IDs. Care stores the ward number within its parent.
- [Review](audit/review.csv) records gaps in numbering for 146 Grama Panchayats, duplicate keys and source label corrections. [District summary](audit/district_summary.csv) distinguishes counts of local bodies from ward rows available for import.
