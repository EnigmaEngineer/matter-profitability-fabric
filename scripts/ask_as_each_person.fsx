// Asks the deployed model which matters each person can see, over XMLA, as that person.
//
//     export XMLA_ENDPOINT="powerbi://api.powerbi.com/v1.0/myorg/<workspace>"
//     export XMLA_TOKEN="$(az account get-access-token --resource https://analysis.windows.net/powerbi/api --query accessToken -o tsv)"
//     dotnet fsi scripts/ask_as_each_person.fsx laleh.pryce@<tenant> ... > seen.json
//     python scripts/compare_walls.py seen.json
//
// TODO(syed): this has never reached a model, because there is no workspace. It needs a real
// Entra account per person, Read and Build on the model for each one, and a caller who is a
// workspace admin. Nobody asked about may hold a workspace role above Viewer. Roles do not
// apply to those people and the comparison will say so.
#r "nuget: Microsoft.AnalysisServices.AdomdClient, 19.114.0"

open System
open System.Data.Common
open System.Text.Json
open Microsoft.AnalysisServices.AdomdClient

let setting name =
    match Environment.GetEnvironmentVariable name with
    | null | "" -> failwith $"{name} is not set"
    | value -> value

let endpoint = setting "XMLA_ENDPOINT"
let token = setting "XMLA_TOKEN"

let matters = "EVALUATE VALUES ( Matter[matter_id] )"
// An error here is an answer too. Some DAX works for an admin and fails under a role.
let measures =
    [ "Not yet billed"
      "Still owed"
      "Collection rate"
      "Overall realization" ]

let read (connection: AdomdConnection) query =
    use command = new AdomdCommand(query, connection)
    use reader = command.ExecuteReader()
    [ while reader.Read() do
          string reader[0] ]

// No Roles property. It would hand the person a role they may not have been given.
let ask (login: string) : obj =
    try
        let where = DbConnectionStringBuilder()
        where["Data Source"] <- endpoint
        where["Initial Catalog"] <- "sm_matter"
        where["Password"] <- token
        where["EffectiveUserName"] <- login
        use connection = new AdomdConnection(where.ConnectionString)
        connection.Open()
        for m in measures do
            read connection $"EVALUATE ROW ( \"value\", [{m}] )" |> ignore
        box (read connection matters)
    with e ->
        box (e.Message.Replace(token, "<token>"))

let logins = fsi.CommandLineArgs |> Array.skip 1

if logins.Length = 0 then
    failwith "name at least one login"

let seen = dict [ for login in logins -> login, ask login ]
printfn "%s" (JsonSerializer.Serialize seen)
